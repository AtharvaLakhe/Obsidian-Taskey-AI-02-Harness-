"""Only a newer release signed by the pinned Taskey publisher can be installed."""
import asyncio
import base64
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, HTTPException

from services.credentials import child_env
from paths import DATA, DESKTOP

VERSION = "1.4.4"
SITE = "https://taskey-travel.vercel.app"
router = APIRouter(prefix="/api/update")
lock = asyncio.Lock()
installer = None


def newer(version):
    return tuple(map(int, version.split("."))) > tuple(map(int, VERSION.split(".")))


def verify(document):
    key = Ed25519PublicKey.from_public_bytes(Path(__file__).with_name("update.pub").read_bytes())
    payload = {k: document[k] for k in ("version", "size", "sha256")}
    key.verify(base64.b64decode(document["signature"], validate=True),
               json.dumps(payload, sort_keys=True).encode())
    if not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", payload["version"]) or not 0 < payload["size"] < 250_000_000:
        raise ValueError("Invalid release")
    return payload


async def latest():
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            response = await client.get(SITE + "/latest.json", headers={"Cache-Control": "no-cache"})
            return verify(response.raise_for_status().json())
    except (httpx.HTTPError, InvalidSignature, KeyError, ValueError, TypeError, OSError):
        raise HTTPException(502, "Could not verify the latest release.")


@router.get("")
async def check():
    release = await latest()
    return {"current": VERSION, "latest": release["version"], "available": newer(release["version"])}


async def download(client, release, path):
    digest = hashlib.sha256()
    async with client.stream("GET", f"{SITE}/Taskey-{release['version']}-Setup.exe") as response:
        response.raise_for_status()
        with path.open("xb") as file:
            async for chunk in response.aiter_bytes():
                if file.tell() + len(chunk) > release["size"]:
                    raise ValueError("Oversized installer")
                digest.update(chunk)
                file.write(chunk)
    if path.stat().st_size != release["size"] or digest.hexdigest() != release["sha256"]:
        raise ValueError("Corrupt download")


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
