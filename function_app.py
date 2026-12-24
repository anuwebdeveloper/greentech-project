"""Azure Functions Python v2 entry point for GreenTech Analytics.

Keeps the exact `from climate import handle` contract so `GET /api/climate`
and `GET /api/health` share identical logic with AWS Lambda.
"""

import json
import os
import azure.functions as func
from data.climate import handle, health_check

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


def _cors_headers() -> dict[str, str]:
    origin = os.getenv("ALLOWED_ORIGINS", "*")
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Headers": "Authorization, Content-Type",
        "Access-Control-Allow-Methods": "GET, OPTIONS",
    }


def _json_response(status: int, body: dict) -> func.HttpResponse:
    return func.HttpResponse(
        json.dumps(body),
        status_code=status,
        mimetype="application/json",
        headers=_cors_headers(),
    )


@app.route(route="climate", methods=["GET", "OPTIONS"])
def climate(req: func.HttpRequest) -> func.HttpResponse:
    if req.method == "OPTIONS":
        return func.HttpResponse("", status_code=204, headers=_cors_headers())
    try:
        status, body = handle(
            req.params.get("city", ""),
            req.headers.get("authorization"),
            "Azure",
        )
        return _json_response(status, body)
    except Exception:
        return _json_response(
            500,
            {
                "error": "internal_server_error",
                "message": "Unhandled exception in Azure Function wrapper.",
                "provider": "Azure",
            },
        )


@app.route(route="health", methods=["GET", "OPTIONS"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    if req.method == "OPTIONS":
        return func.HttpResponse("", status_code=204, headers=_cors_headers())
    status, body = health_check("Azure")
    return _json_response(status, body)
