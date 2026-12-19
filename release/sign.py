"""Release signing is separate from the application. Only the public key ships."""
import base64
import hashlib
import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
KEY = Path(os.getenv("TASKEY_RELEASE_KEY", str(Path.home() / ".taskey-release" / "signing.key")))
PUBLIC = ROOT / "backend" / "services" / "update.pub"


def main():
    if sys.argv[1:] == ["--init"]:
        if PUBLIC.exists():
            raise SystemExit("Public key already pinned. Restore the original signing key.")
        KEY.parent.mkdir(exist_ok=True, parents=True)
        private = Ed25519PrivateKey.generate()
        with KEY.open("xb") as f:
            f.write(private.private_bytes_raw())
        PUBLIC.write_bytes(private.public_key().public_bytes_raw())
        return
    private = Ed25519PrivateKey.from_private_bytes(KEY.read_bytes())
    if private.public_key().public_bytes_raw() != PUBLIC.read_bytes():
        raise SystemExit("Wrong signing key")
    version, directory = sys.argv[1:]
    folder = Path(directory)
    setup = folder / f"Taskey-{version}-Setup.exe"
    payload = {"version": version, "size": setup.stat().st_size,
               "sha256": hashlib.sha256(setup.read_bytes()).hexdigest()}
    signature = private.sign(json.dumps(payload, sort_keys=True).encode())
    payload["signature"] = base64.b64encode(signature).decode()
    (folder / "latest.json").write_text(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
