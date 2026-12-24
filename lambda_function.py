"""AWS Lambda Python 3.12 entry point for GreenTech Analytics.

Supports both API Gateway HTTP API (v2.0) and REST API (v1.0) event formats,
as well as direct Lambda Function URLs.
"""

import json
import os
from typing import Any
from data.climate import handle, health_check


def _cors_headers() -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": os.getenv("ALLOWED_ORIGINS", "*"),
        "Access-Control-Allow-Headers": "Authorization, Content-Type",
        "Access-Control-Allow-Methods": "GET, OPTIONS",
    }


def _response(status: int, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": _cors_headers(),
        "body": "" if body is None else json.dumps(body),
    }


def _get_method(event: dict[str, Any]) -> str:
    http_ctx = (event.get("requestContext") or {}).get("http") or {}
    return (http_ctx.get("method") or event.get("httpMethod") or "GET").upper()


def _get_path(event: dict[str, Any]) -> str:
    return (event.get("rawPath") or event.get("path") or "/climate").rstrip("/") or "/"


def _get_header(headers: dict[str, Any] | None, target: str) -> str | None:
    if not headers:
        return None
    target_lower = target.lower()
    for k, v in headers.items():
        if str(k).lower() == target_lower:
            return str(v) if v is not None else None
    return None


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Unified AWS Lambda handler delegating to climate.handle / climate.health_check."""
    event = event or {}
    method = _get_method(event)
    if method == "OPTIONS":
        return _response(204, None)

    path = _get_path(event).lower()
    if path.endswith("/health"):
        status, body = health_check("AWS")
        return _response(status, body)

    if method != "GET":
        return _response(
            405,
            {
                "error": "method_not_allowed",
                "message": "Only GET and OPTIONS are supported.",
                "provider": "AWS",
            },
        )

    params = event.get("queryStringParameters") or {}
    city = params.get("city", "")
    auth_header = _get_header(event.get("headers"), "authorization")

    try:
        status, body = handle(city, auth_header, "AWS")
        return _response(status, body)
    except Exception:
        return _response(
            500,
            {
                "error": "internal_server_error",
                "message": "Unhandled exception in AWS Lambda wrapper.",
                "provider": "AWS",
            },
        )
