import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import httpx
from cryptography.exceptions import InvalidSignature

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from services import updates


class ReleaseTests(unittest.IsolatedAsyncioTestCase):
    def test_version(self):
        self.assertFalse(updates.newer(updates.VERSION))
        self.assertFalse(updates.newer("0.90.5"))
        self.assertTrue(updates.newer("100.0.0"))

    def test_signature(self):
        release = Path(__file__).resolve().parents[1] / "release/public/latest.json"
        if not release.exists():
            release = Path(__file__).parent / "fixtures" / "release-1.4.4.json"
        doc = json.loads(release.read_text())
        self.assertEqual(updates.verify(doc)["version"], "1.4.4" if release.name.startswith("release-") else updates.VERSION)
        with self.assertRaises(InvalidSignature):
            updates.verify(doc | {"size": doc["size"] + 1})

    def test_manifest_shape_before_signature_check(self):
        valid = json.loads((Path(__file__).parent / "fixtures" / "release-1.4.4.json").read_text())
        for fields in ({"size": True}, {"version": "next"}, {"sha256": "unknown"},
                       {"sha256": 123}, {"extra": "field"}, {"signature": None}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                updates.verify(valid | fields)

    async def test_download_integrity(self):
        manifest = dict(version="2.0.0", size=4, sha256=hashlib.sha256(b"good").hexdigest())
        with tempfile.TemporaryDirectory() as folder:
            for i, body in enumerate([b"good", b"bad!", b"short", b""]):
                transport = httpx.MockTransport(lambda req: httpx.Response(200, content=body))
                async with httpx.AsyncClient(transport=transport) as client:
                    path = Path(folder) / str(i)
                    if i == 0:
                        await updates.download(client, manifest, path)
                        self.assertEqual(path.read_bytes(), body)
                    else:
                        with self.assertRaises(ValueError):
                            await updates.download(client, manifest, path)
                        self.assertFalse(path.exists())
                        self.assertFalse(path.with_suffix('.part').exists())

    async def test_upgrade_requires_newer_release_and_valid_download(self):
        from unittest.mock import AsyncMock, patch
        from fastapi import HTTPException
        release = {"version": "100.0.0", "size": 4, "sha256": "fixture"}
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(updates, "DATA", Path(folder)),
              patch.object(updates, "installer", None),
              patch.object(updates, "DESKTOP", True),
              patch.object(updates, "latest", AsyncMock(return_value=release)),
              patch.object(updates, "download", AsyncMock()) as download,
              patch.object(updates.subprocess, "Popen") as run):
            with self.assertRaises(HTTPException):
                await updates.install("0.0.1")
            download.assert_not_called()
            download.side_effect = ValueError("Corrupt download")
            with self.assertRaises(HTTPException):
                await updates.install(release["version"])
            run.assert_not_called()
            download.side_effect = None
            self.assertTrue((await updates.install(release["version"]))["ready"])
            run.return_value.poll.return_value = None
            with self.assertRaises(HTTPException):
                await updates.install(release["version"])
            run.assert_called_once()
            self.assertTrue(run.call_args.kwargs["close_fds"])
