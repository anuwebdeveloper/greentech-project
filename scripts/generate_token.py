"""Generate a signed HS256 JWT Bearer token for testing AWS Lambda, Azure Functions, and Locust."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import time


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def mint_hs256_jwt(secret: str, subject: str, issuer: str, audience: str, ttl_seconds: int) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": subject,
        "iss": issuer,
        "aud": audience,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    h = b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p = b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), f"{h}.{p}".encode("ascii"), hashlib.sha256).digest()
    return f"{h}.{p}.{b64url(sig)}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Mint an HS256 JWT for GreenTech Climate API testing.")
    parser.add_argument("--secret", required=True, help="JWT_SECRET configured on your function app / Lambda.")
    parser.add_argument("--sub", default="greentech-demo-user", help="JWT subject claim.")
    parser.add_argument("--iss", default="greentech-analytics", help="JWT issuer claim.")
    parser.add_argument("--aud", default="climate-api", help="JWT audience claim.")
    parser.add_argument("--ttl", type=int, default=3600, help="Token lifetime in seconds (default: 3600).")
    args = parser.parse_args()
    print(mint_hs256_jwt(args.secret, args.sub, args.iss, args.aud, args.ttl))


if __name__ == "__main__":
    main()
