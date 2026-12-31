import base64
import hashlib
import json
import time


def b64url(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def solve(challenge, timeout=60.0, limit=2000000):
    params = dict((challenge or {}).get("parameters") or {})
    nonce = bytes.fromhex(str(params.get("nonce") or ""))
    salt = bytes.fromhex(str(params.get("salt") or ""))
    prefix = str(params.get("keyPrefix") or "").lower()
    cost = int(params.get("cost") or 0)
    keylen = int(params.get("keyLength") or 32)
    alg = str(params.get("algorithm") or "PBKDF2/SHA-256").split("/")[-1].replace("-", "").lower()
    started = time.time()
    for counter in range(max(0, limit)):
        if time.time() - started > max(1.0, timeout):
            return None
        key = hashlib.pbkdf2_hmac(alg, nonce + counter.to_bytes(4, "big"), salt, cost, keylen)
        if key.hex().startswith(prefix):
            return {"counter": counter, "derivedKey": key.hex(), "time": round((time.time() - started) * 1000.0, 1)}
    return None


def solution(challenge, timeout=60.0):
    sol = solve(challenge, timeout=timeout)
    if not sol:
        return None
    return {"challenge": challenge, "solution": sol}


def header(proof):
    return b64url(json.dumps({"k": proof}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
