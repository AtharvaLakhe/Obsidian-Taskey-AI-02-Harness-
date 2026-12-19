"""Verify the public manifest and installation bytes without launching setup."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile

import httpx

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))
from services import updates


async def main():
    published = await updates.latest()
    built = updates.verify(json.loads((root / "release/public/latest.json").read_text()))
    if built != published or published["version"] != updates.VERSION:
        raise RuntimeError("Published release does not match this build")
    with tempfile.TemporaryDirectory() as folder:
        async with httpx.AsyncClient(timeout=90) as client:
            await updates.download(client, published, Path(folder) / "download.bin")
    print("Verified", published)


if __name__ == "__main__":
    asyncio.run(main())
