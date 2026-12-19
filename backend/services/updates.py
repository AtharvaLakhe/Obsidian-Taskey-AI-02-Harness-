"""Only a newer release signed by the pinned Taskey publisher can be installed."""
import asyncio
import base64
import hashlib
import json
import re
import os
import shutil
import time
import subprocess
import tempfile
from pathlib import Path

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, HTTPException

from services.credentials import child_env
from paths import DATA, DESKTOP

VERSION = "1.4.6"
SITE = "https://taskey-travel.vercel.app"
router = APIRouter(prefix="/api/update")
lock = asyncio.Lock()
installer = None


def cleanup() -> None:
    """Retire old installer directories. Skip active processes and uncertain paths."""
    cutoff = time.time() - 3600
    for folder in DATA.glob("update-*"):
        try:
            if (not folder.is_dir() or folder.is_symlink() or os.path.isjunction(folder)
                    or folder.resolve().parent != DATA.resolve() or folder.stat().st_mtime >= cutoff):
                continue
            if installer is not None and installer.poll() is None and Path(installer.args[0]).parent == folder:
                continue
            # An installer started by the previous instance can still be running.
            # Windows denies opening a mapped executable for writing. Never truncate it.
            if os.name == "nt":
                for exe in folder.glob("*.exe"):
                    if exe.is_symlink():
                        raise OSError("Unexpected installer link")
                    with exe.open("r+b"):
                        pass
            shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            continue


def newer(version):
    return tuple(map(int, version.split("."))) > tuple(map(int, VERSION.split(".")))


def verify(document):
    if (not isinstance(document, dict) or set(document) != {"version", "size", "sha256", "signature"}
            or not isinstance(document["version"], str)
            or not re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", document["version"])
            or type(document["size"]) is not int or not 0 < document["size"] < 250_000_000
            or not isinstance(document["sha256"], str) or not re.fullmatch("[0-9a-f]{64}", document["sha256"])
            or not isinstance(document["signature"], str) or len(document["signature"]) != 88):
        raise ValueError("Invalid release")
    key = Ed25519PublicKey.from_public_bytes(Path(__file__).with_name("update.pub").read_bytes())
    payload = {k: document[k] for k in ("version", "size", "sha256")}
    key.verify(base64.b64decode(document["signature"], validate=True),
               json.dumps(payload, sort_keys=True).encode())
    return payload


async def latest():
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            async with client.stream("GET", SITE + "/latest.json",
                                     headers={"Cache-Control": "no-cache", "Accept-Encoding": "identity"}) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > 4096:
                        raise ValueError("Release metadata is too large")
                    data.extend(chunk)
                return verify(json.loads(data))
    except (httpx.HTTPError, InvalidSignature, KeyError, ValueError, TypeError, OSError):
        raise HTTPException(502, "Could not verify the latest release.")


@router.get("")
async def check():
    release = await latest()
    return {"current": VERSION, "latest": release["version"], "available": newer(release["version"])}


async def download(client, release, path):
    digest = hashlib.sha256()
    partial = path.with_suffix(".part")
    file = partial.open("xb")
    try:
        with file:
            async with client.stream("GET", f"{SITE}/Taskey-{release['version']}-Setup.exe",
                                     headers={"Accept-Encoding": "identity"}) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    if file.tell() + len(chunk) > release["size"]:
                        raise ValueError("Oversized installer")
                    digest.update(chunk)
                    file.write(chunk)
        if partial.stat().st_size != release["size"] or digest.hexdigest() != release["sha256"]:
            raise ValueError("Corrupt download")
        partial.rename(path)
    finally:
        partial.unlink(missing_ok=True)


@router.post("/{version}")
async def install(version: str):
    global installer
    if installer is not None and installer.poll() is None:
        raise HTTPException(409, "Setup is already open. Continue in the Taskey setup window.")
    if not DESKTOP or lock.locked():
        raise HTTPException(409, "Installer unavailable.")
    async with lock:
        release = await latest()
        if version != release["version"] or not newer(version):
            raise HTTPException(409, "Check for updates again.")
        try:
            folder = Path(tempfile.mkdtemp(prefix="update-", dir=DATA))
            path = folder / "TaskeySetup.exe"
            async with httpx.AsyncClient(timeout=60) as client:
                await download(client, release, path)
            installer = subprocess.Popen([str(path), "/CURRENTUSER"], cwd=folder, close_fds=True, env=child_env())
        except (OSError, ValueError, httpx.HTTPError):
            raise HTTPException(502, "Installer download or verification failed.")
        return {"ready": True}
