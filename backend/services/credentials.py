"""Local-only per-user secrets. Do not put keys into child process environments."""
import os
import sys
import tempfile
from pathlib import Path

import httpx
from fastapi import HTTPException

from paths import DATA, DESKTOP

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import win32crypt

_session: dict[str, str] = {}


def _file(name: str) -> Path:
    return DATA / "keys" / (name + ".dpapi")


def get(name: str) -> str:
    if name in _session:
        return _session[name]
    if WINDOWS and DESKTOP and _file(name).exists():
        try:
            _session[name] = win32crypt.CryptUnprotectData(
                _file(name).read_bytes(), None, None, None, 1
            )[1].decode("utf8")
            return _session[name]
        except Exception:
            # A different Windows account cannot read this secret.
            pass
    return os.getenv(name, "").strip()


def save(name: str, value: str):
    if WINDOWS and DESKTOP:
        path = _file(name)
        try:
            if value:
                path.parent.mkdir(parents=True, exist_ok=True)
                protected = win32crypt.CryptProtectData(value.encode(), "Taskey", None, None, None, 1)
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
                    file.write(protected)
                os.replace(file.name, path)
            else:
                path.unlink(missing_ok=True)
        except Exception:
            raise HTTPException(500, "Windows could not update your saved key. Check access to the Taskey folder.") from None
    _session[name] = value


async def set_olostep(value: str):
    if value:
        if not value.isascii() or not value.isprintable() or len(value) > 500:
            raise HTTPException(400, "Paste a valid Olostep API key.")
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                response = await client.get("https://api.olostep.com/user/credits/info",
                                            headers={"Authorization": "Bearer " + value})
        except httpx.HTTPError:
            raise HTTPException(503, "Could not reach Olostep. Check your internet connection and try again.") from None
        if response.status_code in (401, 403):
            raise HTTPException(400, "Olostep rejected the key. Copy the active API key from your dashboard.")
        if not response.is_success:
            raise HTTPException(502, f"Olostep could not validate your key (HTTP {response.status_code}). Try again later.")
    save("OLOSTEP_API_KEY", value)


async def set_gemini(value: str):
    """Gemini plans every desktop and web goal. Checked against Google before saving."""
    if value:
        if not value.isascii() or not value.isprintable() or len(value) > 200:
            raise HTTPException(400, "Paste a valid Gemini API key.")
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                response = await client.get("https://generativelanguage.googleapis.com/v1beta/models",
                                            params={"pageSize": 1}, headers={"x-goog-api-key": value})
        except httpx.HTTPError:
            raise HTTPException(503, "Could not reach Google. Check your internet connection and try again.") from None
        if response.status_code in (400, 401, 403):
            raise HTTPException(400, "Google rejected the key. Create one at aistudio.google.com/apikey.")
        if not response.is_success:
            raise HTTPException(502, f"Google could not validate your key (HTTP {response.status_code}). Try again later.")
    save("GEMINI_API_KEY", value)
