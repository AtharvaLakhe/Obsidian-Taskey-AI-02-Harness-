"""Cheap auth + shape probe. 1 credit."""
import asyncio, json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
for line in (Path(__file__).resolve().parents[1] / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

from services.olostep import OlostepClient


async def main():
    client = OlostepClient(use_cache=False)
    print("configured:", client.configured)
    result = await client.scrape("https://example.com", formats=["markdown"])
    print("KEYS:", list(result.keys()) if isinstance(result, dict) else type(result))
    print("SNIPPET:", json.dumps(result, default=str)[:400])
    print("TELEMETRY:", json.dumps(client.telemetry()["calls"], indent=1)[:600])
    print("credits_used:", client.telemetry()["credits_used"])


asyncio.run(main())
