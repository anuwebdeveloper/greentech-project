"""Shared multi-cloud climate processing module for AWS Lambda and Azure Functions.

Entry-point contract (matches function_app.py):
    status_code, body = handle(city, auth_header, provider)
        -> tuple[int, dict]

Designed with Python 3.12 standard library only so both AWS Lambda and Azure
Functions cold-start cleanly without extra compiled dependencies.
Optional cloud storage backends (S3 / Azure Blob) are lazy-imported only when
explicitly enabled via PROVIDER_STORAGE_BACKEND.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("greentech.climate")
if not logger.handlers:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

CITY_PATTERN = re.compile(r"^[\w\s\-\.,\'’]{1,80}$", re.UNICODE)
AQI_LABELS = {
    1: "Good",
    2: "Fair",
    3: "Moderate",
    4: "Poor",
    5: "Very Poor",
}

DEFAULT_CSV_PATH = Path(__file__).resolve().parent / "data" / "climate_baselines.csv"

# Warm-container cache for baseline dataset
_BASELINE_CACHE: dict[str, Any] = {
    "source_key": None,
    "loaded_at": 0.0,
    "backend": "unloaded",
    "rows": {},  # (city_lower, month_int) -> dict
    "cities": {},  # city_lower -> {"city": ..., "country": ...}
}


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _extract_bearer_token(auth_header: str | None) -> str | None:
    if not auth_header or not isinstance(auth_header, str):
        return None
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def _verify_hs256_jwt(token: str, secret: str) -> tuple[bool, str | None, str]:
    """Verify an HS256 JWT using Python stdlib only.

    Returns (is_valid, subject, reason).
    """
    parts = token.split(".")
    if len(parts) != 3:
        return False, None, "Malformed JWT structure."

    header_b64, payload_b64, signature_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return False, None, "Invalid JWT encoding."

    if header.get("alg") != "HS256":
        return False, None, "Unsupported JWT algorithm; expected HS256."

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(
        secret.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    try:
        provided_sig = _b64url_decode(signature_b64)
    except Exception:
        return False, None, "Invalid JWT signature encoding."

    if not hmac.compare_digest(expected_sig, provided_sig):
        return False, None, "Invalid JWT signature."

    now = int(time.time())
    leeway = int(os.getenv("JWT_LEEWAY_SECONDS", "30"))

    exp = payload.get("exp")
    if exp is not None:
        if not isinstance(exp, (int, float)) or now > exp + leeway:
            return False, None, "JWT token has expired."

    nbf = payload.get("nbf")
    if nbf is not None:
        if not isinstance(nbf, (int, float)) or now + leeway < nbf:
            return False, None, "JWT token is not yet valid."

    expected_iss = os.getenv("JWT_ISSUER", "").strip()
    if expected_iss and payload.get("iss") != expected_iss:
        return False, None, "Invalid JWT issuer."

    expected_aud = os.getenv("JWT_AUDIENCE", "").strip()
    if expected_aud:
        aud = payload.get("aud")
        aud_list = aud if isinstance(aud, list) else [aud]
        if expected_aud not in aud_list:
            return False, None, "Invalid JWT audience."

    subject = str(payload.get("sub") or "authenticated-client")
    return True, subject, "ok"


def _auth_config_mode() -> str:
    if os.getenv("JWT_SECRET", "").strip():
        return "jwt_hs256"
    if os.getenv("API_BEARER_TOKEN", "").strip():
        return "static_bearer"
    if _env_bool("ALLOW_DEV_OPEN_AUTH", False):
        return "dev_bypass"
    return "unconfigured"


def authenticate(auth_header: str | None) -> tuple[bool, int, str | None, str]:
    """Authenticate an incoming Authorization header.

    Returns (ok, http_status_if_error, subject, mode_or_reason).
    """
    mode = _auth_config_mode()
    if mode == "dev_bypass":
        return True, 200, "dev-anonymous", "dev_bypass"

    if mode == "unconfigured":
        return (
            False,
            500,
            None,
            "Authentication is not configured. Set JWT_SECRET, API_BEARER_TOKEN, "
            "or explicitly set ALLOW_DEV_OPEN_AUTH=true for local development.",
        )

    token = _extract_bearer_token(auth_header)
    if not token:
        return False, 401, None, "Missing or malformed Authorization: Bearer token."

    if mode == "jwt_hs256":
        ok, subject, reason = _verify_hs256_jwt(token, os.environ["JWT_SECRET"].strip())
        if not ok:
            return False, 401, None, reason
        return True, 200, subject, "jwt_hs256"

    expected = os.environ["API_BEARER_TOKEN"].strip()
    if hmac.compare_digest(token.encode("utf-8"), expected.encode("utf-8")):
        return True, 200, "api-token-client", "static_bearer"
    return False, 401, None, "Invalid Bearer token."


def _parse_csv_text(text: str) -> tuple[dict[tuple[str, int], dict[str, Any]], dict[str, dict[str, str]]]:
    rows: dict[tuple[str, int], dict[str, Any]] = {}
    cities: dict[str, dict[str, str]] = {}
    reader = csv.DictReader(text.splitlines())
    for raw in reader:
        city = (raw.get("city") or "").strip()
        if not city:
            continue
        country = (raw.get("country") or "").strip()
        month = int(raw["month"])
        key = (city.lower(), month)
        rows[key] = {
            "city": city,
            "country": country,
            "month": month,
            "avg_temp_c": float(raw["avg_temp_c"]),
            "avg_humidity_pct": float(raw["avg_humidity_pct"]),
            "avg_rainfall_mm": float(raw["avg_rainfall_mm"]),
            "source_tag": (raw.get("source_tag") or "csv_baseline").strip(),
        }
        cities[city.lower()] = {"city": city, "country": country}
    return rows, cities


def _load_remote_csv(backend: str) -> tuple[str | None, str]:
    """Attempt to read baseline CSV from S3 or Azure Blob Storage."""
    if backend == "s3":
        bucket = os.getenv("S3_BUCKET", "").strip()
        key = os.getenv("S3_KEY", "climate_baselines.csv").strip()
        if not bucket:
            return None, "s3_missing_bucket"
        import boto3  # lazy import

        obj = boto3.client("s3").get_object(Bucket=bucket, Key=key)
        return obj["Body"].read().decode("utf-8"), f"s3://{bucket}/{key}"

    if backend == "azure_blob":
        conn = os.getenv("AZURE_STORAGE_CONNECTION_STRING", "").strip()
        container = os.getenv("AZURE_BLOB_CONTAINER", "climate-data").strip()
        blob_name = os.getenv("AZURE_BLOB_NAME", "climate_baselines.csv").strip()
        if not conn:
            return None, "azure_blob_missing_connection"
        from azure.storage.blob import BlobServiceClient  # lazy import

        client = BlobServiceClient.from_connection_string(conn)
        blob = client.get_blob_client(container=container, blob=blob_name)
        return blob.download_blob().readall().decode("utf-8"), f"azure_blob://{container}/{blob_name}"

    return None, "unsupported_backend"


def load_baselines() -> tuple[dict[tuple[str, int], dict[str, Any]], dict[str, dict[str, str]], bool, str]:
    """Return (rows, cities, cache_hit, backend_label)."""
    ttl_seconds = float(os.getenv("BASELINE_CACHE_TTL_SECONDS", "300"))
    backend = os.getenv("PROVIDER_STORAGE_BACKEND", "local").strip().lower()
    csv_path = os.getenv("BASELINE_CSV_PATH", str(DEFAULT_CSV_PATH)).strip()
    source_key = f"{backend}:{csv_path}:{os.getenv('S3_BUCKET', '')}:{os.getenv('S3_KEY', '')}:{os.getenv('AZURE_BLOB_CONTAINER', '')}:{os.getenv('AZURE_BLOB_NAME', '')}"

    now = time.monotonic()
    if (
        _BASELINE_CACHE["source_key"] == source_key
        and _BASELINE_CACHE["rows"]
        and (now - _BASELINE_CACHE["loaded_at"]) < ttl_seconds
    ):
        return (
            _BASELINE_CACHE["rows"],
            _BASELINE_CACHE["cities"],
            True,
            _BASELINE_CACHE["backend"],
        )

    csv_text: str | None = None
    backend_label = "local_csv"

    if backend in {"s3", "azure_blob"}:
        try:
            csv_text, backend_label = _load_remote_csv(backend)
            if csv_text is None:
                logger.warning("Remote baseline backend unavailable (%s); falling back to local CSV.", backend_label)
        except Exception as exc:
            logger.warning("Remote baseline load failed (%s): %s; falling back to local CSV.", backend, exc)
            csv_text = None

    if csv_text is None:
        path = Path(csv_path)
        csv_text = path.read_text(encoding="utf-8")
        backend_label = "local_csv_fallback" if backend in {"s3", "azure_blob"} else "local_csv"

    rows, cities = _parse_csv_text(csv_text)
    _BASELINE_CACHE.update(
        {
            "source_key": source_key,
            "loaded_at": now,
            "backend": backend_label,
            "rows": rows,
            "cities": cities,
        }
    )
    return rows, cities, False, backend_label


def _http_get_json(url: str, timeout: float) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(url, headers={"User-Agent": "GreenTech-Climate-Service/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _fetch_openweather(city: str, api_key: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None, int | None]:
    """Fetch current weather (and optional AQI) from OpenWeatherMap.

    Returns (weather_dict, air_quality_dict, error_reason, http_status).
    """
    timeout = float(os.getenv("HTTP_TIMEOUT_SECONDS", "4.0"))
    encoded_city = urllib.parse.quote(city)
    weather_url = (
        f"https://api.openweathermap.org/data/2.5/weather"
        f"?q={encoded_city}&appid={urllib.parse.quote(api_key)}&units=metric"
    )
    try:
        _, data = _http_get_json(weather_url, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None, None, f"City '{city}' was not found by OpenWeatherMap.", 404
        return None, None, f"OpenWeatherMap HTTP {exc.code}.", exc.code
    except Exception as exc:
        return None, None, f"OpenWeatherMap request failed: {type(exc).__name__}.", None

    main = data.get("main") or {}
    wind = data.get("wind") or {}
    coords = data.get("coord") or {}
    weather_list = data.get("weather") or [{}]
    sys_info = data.get("sys") or {}

    weather = {
        "city": data.get("name") or city,
        "country": sys_info.get("country") or "",
        "temp_c": round(float(main.get("temp", 0.0)), 2),
        "feels_like_c": round(float(main.get("feels_like", main.get("temp", 0.0))), 2),
        "humidity_pct": float(main.get("humidity", 0.0)),
        "pressure_hpa": main.get("pressure"),
        "wind_speed_ms": round(float(wind.get("speed", 0.0)), 2),
        "condition": weather_list[0].get("description", "unknown").title(),
        "lat": coords.get("lat"),
        "lon": coords.get("lon"),
    }

    air_quality = None
    if _env_bool("ENABLE_AIR_QUALITY", True) and coords.get("lat") is not None and coords.get("lon") is not None:
        aqi_url = (
            f"https://api.openweathermap.org/data/2.5/air_pollution"
            f"?lat={coords['lat']}&lon={coords['lon']}&appid={urllib.parse.quote(api_key)}"
        )
        try:
            _, aqi_data = _http_get_json(aqi_url, timeout=min(timeout, 2.5))
            entry = (aqi_data.get("list") or [{}])[0]
            aqi_index = int((entry.get("main") or {}).get("aqi", 0))
            components = entry.get("components") or {}
            air_quality = {
                "aqi_index": aqi_index,
                "aqi_label": AQI_LABELS.get(aqi_index, "Unknown"),
                "pm2_5": components.get("pm2_5"),
                "pm10": components.get("pm10"),
                "co": components.get("co"),
                "no2": components.get("no2"),
                "source": "openweathermap_air_pollution",
            }
        except Exception as exc:
            logger.warning("Air quality enrichment skipped: %s", type(exc).__name__)
            air_quality = {
                "aqi_index": None,
                "aqi_label": "Unavailable",
                "source": "air_quality_fallback",
            }

    return weather, air_quality, None, 200


def _compute_analysis(weather: dict[str, Any], baseline: dict[str, Any] | None, degraded: bool) -> dict[str, Any]:
    if not baseline:
        return {
            "temp_anomaly_c": None,
            "humidity_anomaly_pct": None,
            "climate_risk_level": "unknown",
            "advisory": "No matching historical baseline found for this city/month. Live metrics returned without anomaly delta.",
        }

    temp_anomaly = round(float(weather["temp_c"]) - float(baseline["avg_temp_c"]), 2)
    hum_anomaly = round(float(weather["humidity_pct"]) - float(baseline["avg_humidity_pct"]), 2)
    abs_delta = abs(temp_anomaly)

    if abs_delta >= 5.0:
        risk = "high"
    elif abs_delta >= 3.0:
        risk = "elevated"
    elif abs_delta >= 1.5:
        risk = "moderate"
    else:
        risk = "low"

    if degraded:
        advisory = (
            "Served from historical baseline fallback while live weather telemetry is unavailable; "
            "retry once upstream connectivity recovers."
        )
    elif temp_anomaly >= 3.0:
        advisory = (
            f"Temperature is {temp_anomaly:+.1f} C above the monthly baseline. "
            "Expect elevated cooling demand and review peak-load energy efficiency."
        )
    elif temp_anomaly <= -3.0:
        advisory = (
            f"Temperature is {temp_anomaly:+.1f} C below the monthly baseline. "
            "Monitor heating load and cold-weather operational scheduling."
        )
    else:
        advisory = (
            f"Conditions track closely to the monthly baseline ({temp_anomaly:+.1f} C variance). "
            "Standard sustainability operations apply."
        )

    return {
        "temp_anomaly_c": temp_anomaly,
        "humidity_anomaly_pct": hum_anomaly,
        "climate_risk_level": risk,
        "advisory": advisory,
    }


def _baseline_as_weather(baseline: dict[str, Any]) -> dict[str, Any]:
    return {
        "city": baseline["city"],
        "country": baseline["country"],
        "temp_c": round(float(baseline["avg_temp_c"]), 2),
        "feels_like_c": round(float(baseline["avg_temp_c"]), 2),
        "humidity_pct": round(float(baseline["avg_humidity_pct"]), 1),
        "pressure_hpa": None,
        "wind_speed_ms": None,
        "condition": "Seasonal Baseline Estimate",
        "lat": None,
        "lon": None,
    }


def health_check(provider: str = "Unknown") -> tuple[int, dict[str, Any]]:
    """Lightweight health probe for dashboards, load tests, and uptime checks."""
    try:
        _, cities, cache_hit, backend = load_baselines()
        baseline_ok = True
        city_count = len(cities)
    except Exception as exc:
        logger.error("Baseline load failed during health check: %s", exc)
        baseline_ok = False
        city_count = 0
        cache_hit = False
        backend = "error"

    status = 200 if baseline_ok else 503
    return status, {
        "status": "ok" if baseline_ok else "degraded",
        "provider": provider,
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "auth_mode": _auth_config_mode(),
        "live_api_configured": bool(os.getenv("OPENWEATHER_API_KEY", "").strip()) and not _env_bool("DEMO_MODE", False),
        "baseline_backend": backend,
        "baseline_cities_loaded": city_count,
        "baseline_cache_hit": cache_hit,
    }


def handle(city: str | None, auth_header: str | None, provider: str) -> tuple[int, dict[str, Any]]:
    """Main shared request handler called by both Azure Functions and AWS Lambda."""
    started = time.perf_counter()
    provider_label = (provider or "Unknown").strip() or "Unknown"

    try:
        # 1. OAuth 2.0 / Bearer token enforcement
        ok, auth_status, subject, auth_info = authenticate(auth_header)
        if not ok:
            return auth_status, {
                "error": "unauthorized" if auth_status == 401 else "server_configuration_error",
                "message": auth_info,
                "provider": provider_label,
                "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            }

        # 2. City input validation
        clean_city = (city or "").strip()
        if not clean_city:
            return 400, {
                "error": "bad_request",
                "message": "Query parameter 'city' is required.",
                "provider": provider_label,
            }
        if not CITY_PATTERN.match(clean_city):
            return 400, {
                "error": "bad_request",
                "message": "Query parameter 'city' contains invalid characters or exceeds 80 chars.",
                "provider": provider_label,
            }

        # 3. Load historical monthly baselines (warm-cached)
        month = datetime.now(timezone.utc).month
        rows, cities, cache_hit, backend_label = load_baselines()
        baseline = rows.get((clean_city.lower(), month))

        # 4. Live API call (or baseline fallback on timeout / outage / demo mode)
        api_key = os.getenv("OPENWEATHER_API_KEY", "").strip()
        demo_mode = _env_bool("DEMO_MODE", False)
        weather = None
        air_quality = None
        fallback_used = False
        degraded = False
        fallback_reason = None
        data_mode = "live"

        if api_key and not demo_mode:
            weather, air_quality, err_msg, err_status = _fetch_openweather(clean_city, api_key)
            if err_status == 404:
                return 404, {
                    "error": "city_not_found",
                    "message": err_msg,
                    "provider": provider_label,
                }
            if weather is None:
                if baseline is not None:
                    weather = _baseline_as_weather(baseline)
                    air_quality = {"aqi_index": None, "aqi_label": "Unavailable", "source": "baseline_fallback"}
                    data_mode = "baseline_fallback"
                    fallback_used = True
                    degraded = True
                    fallback_reason = err_msg
                else:
                    return 503, {
                        "error": "upstream_unavailable",
                        "message": err_msg or "Upstream weather service unavailable and no local baseline exists.",
                        "provider": provider_label,
                    }
        else:
            if baseline is None:
                sample_cities = sorted(v["city"] for v in cities.values())
                return 404, {
                    "error": "city_not_found",
                    "message": (
                        f"No sample baseline found for '{clean_city}'. "
                        "Configure OPENWEATHER_API_KEY for arbitrary global cities."
                    ),
                    "available_sample_cities": sample_cities,
                    "provider": provider_label,
                }
            weather = _baseline_as_weather(baseline)
            air_quality = {"aqi_index": None, "aqi_label": "Not fetched (demo/baseline mode)", "source": "baseline_sample"}
            data_mode = "baseline_sample"
            fallback_used = False
            degraded = False
            fallback_reason = "DEMO_MODE enabled" if demo_mode else "OPENWEATHER_API_KEY not configured"

        # 5. Anomaly & sustainability insight
        analysis = _compute_analysis(weather, baseline, degraded=degraded)
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)

        payload: dict[str, Any] = {
            "provider": provider_label,
            "city": weather["city"],
            "country": weather["country"],
            "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "data_mode": data_mode,
            "degraded": degraded,
            "fallback_used": fallback_used,
            "weather": weather,
            "air_quality": air_quality,
            "baseline": baseline,
            "analysis": analysis,
            "meta": {
                "processing_ms": elapsed_ms,
                "auth_mode": auth_info,
                "auth_subject": subject,
                "baseline_cache_hit": cache_hit,
                "baseline_source": backend_label,
            },
        }
        if fallback_reason:
            payload["meta"]["fallback_reason"] = fallback_reason

        return 200, payload

    except Exception:
        logger.exception("Unhandled error inside climate.handle")
        return 500, {
            "error": "internal_server_error",
            "message": "An unexpected error occurred while processing climate data.",
            "provider": provider_label,
            "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
