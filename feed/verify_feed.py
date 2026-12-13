#!/usr/bin/env python3
"""Verify a published feed: Ed25519 signature over the exact manifest.json bytes, every file's sha256 + size.
usage: verify_feed.py <dir-or-https-base-url> <public key, base64 of the raw 32 bytes>"""
import base64, hashlib, json, os, sys, urllib.request
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
base, pub = sys.argv[1].rstrip("/"), sys.argv[2].strip()
def get(n):
    if base.startswith("http"):
        req = urllib.request.Request(base + "/" + n, headers={"User-Agent": "casevac-feed-verify", "Cache-Control": "no-cache"})
        return urllib.request.urlopen(req, timeout=120).read()
    return open(os.path.join(base, n), "rb").read()
m = get("manifest.json"); sig = base64.b64decode(get("manifest.json.sig").strip())
Ed25519PublicKey.from_public_bytes(base64.b64decode(pub)).verify(sig, m)     # raises on mismatch
man = json.loads(m); ok = True
print("signature OK; version", man["version"], "generated_at", man["generated_at"])
for f in man["files"]:
    b = get(f["name"]); good = hashlib.sha256(b).hexdigest() == f["sha256"] and len(b) == f["bytes"]
    ok &= good; print(("OK  " if good else "BAD ") + f["name"], len(b), "bytes")
sys.exit(0 if ok else 1)
