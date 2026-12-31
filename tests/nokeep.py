import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import engines, proofwork

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def main():
    nonce = bytes(range(16))
    salt = bytes(range(16, 32))
    prefix = hashlib.pbkdf2_hmac("sha256", nonce + (7).to_bytes(4, "big"), salt, 1000, 32).hex()[:16]
    challenge = {"parameters": {"nonce": nonce.hex(), "salt": salt.hex(), "keyLength": 32, "cost": 1000, "keyPrefix": prefix, "algorithm": "PBKDF2/SHA-256"}}
    sol = proofwork.solve(challenge, timeout=10)
    ck("proof.counter", bool(sol) and sol.get("counter") == 7, sol)
    ck("proof.hex", bool(sol) and len(sol.get("derivedKey") or "") == 64)
    header = proofwork.header({"challenge": challenge, "solution": sol})
    ck("proof.header", header and "=" not in header and len(header) > 40)
    ck("engines.nokeep", engines.PRESETS.get("nokeep", {}).get("kind") == "nokeep")
    ck("engines.order", "nokeep" in engines.ORDER and engines.ORDER[0] == "nokeep" and engines.ORDER[-1] == "agent123")
    print("全部通过" if not FAILS else "失败 %d 项" % len(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
