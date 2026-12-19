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
_configured: dict[str, str] = {}


def load_settings() -> None:
    """Load only Taskey settings. Keep private file values out of os.environ."""
    from dotenv import dotenv_values
    if os.getenv("PYTHON_DOTENV_DISABLED") == "1":
        return
    settings = {"OLLAMA_BASE_URL", "LOCAL_MODEL", "DATA_MODE", "HEADLESS_BROWSER",
                "TASKEY_BROWSER_MODEL", "TASKEY_DESKTOP_MODEL", "TASKEY_EMAIL_MODEL", "TASKEY_FREEFALL_HOME"}
    for key, value in dotenv_values(DATA / ".env", interpolate=False).items():
        if value is None:
            continue
        if key in {"OLOSTEP_API_KEY", "GEMINI_API_KEY", "OCR_SPACE_API_KEY", "LOCAL_API_KEY"}:
            _configured[key] = value.strip()
        elif key in settings:
            os.environ.setdefault(key, value)


def migrate_env() -> None:
    """Move desktop provider keys to DPAPI without rewriting unrelated settings."""
    if not DESKTOP or not WINDOWS:
        return
    from io import StringIO
    from dotenv.parser import parse_stream

    path = DATA / ".env"
    tmp = None
    try:
        original = path.read_bytes()
        bindings = list(parse_stream(StringIO(original.decode("utf-8-sig"), newline="")))
        names = {"GEMINI_API_KEY", "OLOSTEP_API_KEY", "OCR_SPACE_API_KEY"}
        values = {item.key: item.value for item in bindings if item.key in names and not item.error}
        moved = set()
        for name, value in values.items():
            if not value or not value.strip() or _file(name).exists():
                continue
            try:
                save(name, value.strip())
            except (OSError, HTTPException):
                continue
            moved.add(name)
            _configured.pop(name, None)
        if not moved:
            return
        # dotenv attaches preceding blank lines to the next binding.
        text = "".join(b.original.string if b.key not in moved or b.error else
                       b.original.string[:len(b.original.string) - len(b.original.string.lstrip("\r\n"))]
                       for b in bindings)
        encoding = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
        with tempfile.NamedTemporaryFile(dir=DATA, delete=False) as file:
            tmp = Path(file.name)
            file.write(text.encode(encoding))
            file.flush()
            os.fsync(file.fileno())
        if path.read_bytes() == original:
            os.replace(tmp, path)
    except (OSError, UnicodeError):
        # Leave the original intact if the file is unreadable, locked or being edited.
        return
    finally:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def child_env() -> dict[str, str]:
    """Minimum environment for launching Windows, Python and browser processes."""
    keep = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE", "TEMP", "TMP",
            "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME", "USERNAME", "USERDOMAIN", "APPDATA",
            "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
            "COMMONPROGRAMFILES", "PSMODULEPATH", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS",
            "LANG", "LC_ALL", "DISPLAY", "XDG_RUNTIME_DIR", "SSL_CERT_FILE", "SSL_CERT_DIR"}
    return {k: v for k, v in os.environ.items() if k.upper() in keep}


def protect_file(path: Path, data: bytes, prefix: bytes = b"") -> None:
    """Protect for this user before any bytes reach disk. Replace only after a complete write."""
    tmp = None
    try:
        protected = win32crypt.CryptProtectData(data, "Taskey", None, None, None, 1)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            tmp = Path(file.name)
            file.write(prefix + protected)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, path)
    except Exception as exc:
        raise OSError("Windows could not protect Taskey data.") from exc
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def unprotect(data: bytes) -> bytes:
    try:
        return win32crypt.CryptUnprotectData(data, None, None, None, 1)[1]
    except Exception as exc:
        raise OSError("Windows could not read protected Taskey data.") from exc


def _file(name: str) -> Path:
    return DATA / "keys" / (name + ".dpapi")


def get(name: str) -> str:
    if name in _session:
        return _session[name]
    if WINDOWS and DESKTOP and _file(name).exists():
        try:
            _session[name] = unprotect(_file(name).read_bytes()).decode("utf8")
            return _session[name]
        except Exception:
            # A different Windows account cannot read this secret.
            pass
    return os.getenv(name, _configured.get(name, "")).strip()


def save(name: str, value: str):
    if WINDOWS and DESKTOP:
        path = _file(name)
        try:
            if value:
                protect_file(path, value.encode())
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
