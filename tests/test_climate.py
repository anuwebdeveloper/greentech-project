"""Unit tests covering climate.handle, health_check, lambda_function, and Azure wrapper contract."""

from __future__ import annotations

import json
import os
import sys
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import data.climate as climate
import lambda_function
from scripts.generate_token import mint_hs256_jwt


TEST_SECRET = "unit-test-secret-key-at-least-32-characters-long"
TEST_ISS = "greentech-analytics"
TEST_AUD = "climate-api"


def _make_token(ttl: int = 3600, secret: str = TEST_SECRET) -> str:
    return mint_hs256_jwt(secret, "tester-1", TEST_ISS, TEST_AUD, ttl)


class ClimateServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "JWT_SECRET": TEST_SECRET,
                "JWT_ISSUER": TEST_ISS,
                "JWT_AUDIENCE": TEST_AUD,
                "OPENWEATHER_API_KEY": "",
                "DEMO_MODE": "true",
                "PROVIDER_STORAGE_BACKEND": "local",
                "BASELINE_CSV_PATH": str(ROOT / "data" / "climate_baselines.csv"),
            },
            clear=False,
        )
        self.env_patch.start()
        climate._BASELINE_CACHE["source_key"] = None

    def tearDown(self) -> None:
        self.env_patch.stop()

    def test_missing_auth_returns_401(self) -> None:
        status, body = climate.handle("Jaipur", None, "Azure")
        self.assertEqual(status, 401)
        self.assertEqual(body["error"], "unauthorized")

    def test_invalid_signature_returns_401(self) -> None:
        bad = _make_token(secret="wrong-secret-012345678901234567890123")
        status, body = climate.handle("Jaipur", f"Bearer {bad}", "Azure")
        self.assertEqual(status, 401)
        self.assertIn("signature", body["message"].lower())

    def test_expired_jwt_returns_401(self) -> None:
        expired = _make_token(ttl=-120)
        status, body = climate.handle("Jaipur", f"Bearer {expired}", "AWS")
        self.assertEqual(status, 401)
        self.assertIn("expired", body["message"].lower())

    def test_blank_city_returns_400(self) -> None:
        tok = _make_token()
        status, body = climate.handle("   ", f"Bearer {tok}", "Azure")
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "bad_request")

    def test_invalid_city_chars_returns_400(self) -> None:
        tok = _make_token()
        status, _ = climate.handle("Jaipur; DROP TABLE cities;", f"Bearer {tok}", "Azure")
        self.assertEqual(status, 400)

    def test_valid_demo_baseline_request(self) -> None:
        tok = _make_token()
        status, body = climate.handle("Jaipur", f"Bearer {tok}", "Azure")
        self.assertEqual(status, 200)
        self.assertEqual(body["provider"], "Azure")
        self.assertEqual(body["city"], "Jaipur")
        self.assertEqual(body["data_mode"], "baseline_sample")
        self.assertEqual(body["analysis"]["temp_anomaly_c"], 0.0)
        self.assertEqual(body["meta"]["auth_subject"], "tester-1")

    def test_unknown_city_demo_returns_404(self) -> None:
        tok = _make_token()
        status, body = climate.handle("Atlantis", f"Bearer {tok}", "AWS")
        self.assertEqual(status, 404)
        self.assertIn("available_sample_cities", body)

    def test_live_api_success_and_aqi(self) -> None:
        tok = _make_token()
        weather_mock = {
            "name": "Jaipur",
            "sys": {"country": "IN"},
            "main": {"temp": 20.5, "feels_like": 20.1, "humidity": 55, "pressure": 1012},
            "wind": {"speed": 3.4},
            "weather": [{"description": "clear sky"}],
            "coord": {"lat": 26.91, "lon": 75.79},
        }
        aqi_mock = {
            "list": [{"main": {"aqi": 2}, "components": {"pm2_5": 11.4, "pm10": 24.0}}]
        }
        with mock.patch.dict(os.environ, {"OPENWEATHER_API_KEY": "fake-key", "DEMO_MODE": "false"}):
            with mock.patch.object(
                climate,
                "_http_get_json",
                side_effect=[(200, weather_mock), (200, aqi_mock)],
            ):
                status, body = climate.handle("Jaipur", f"Bearer {tok}", "AWS")
        self.assertEqual(status, 200)
        self.assertEqual(body["data_mode"], "live")
        self.assertFalse(body["fallback_used"])
        self.assertEqual(body["air_quality"]["aqi_label"], "Fair")
        self.assertIsNotNone(body["analysis"]["temp_anomaly_c"])

    def test_live_api_timeout_falls_back_to_baseline(self) -> None:
        tok = _make_token()
        with mock.patch.dict(os.environ, {"OPENWEATHER_API_KEY": "fake-key", "DEMO_MODE": "false"}):
            with mock.patch.object(climate, "_http_get_json", side_effect=TimeoutError("timed out")):
                status, body = climate.handle("Jaipur", f"Bearer {tok}", "Azure")
        self.assertEqual(status, 200)
        self.assertEqual(body["data_mode"], "baseline_fallback")
        self.assertTrue(body["fallback_used"])
        self.assertTrue(body["degraded"])

    def test_live_api_404_propagates(self) -> None:
        tok = _make_token()
        err = urllib.error.HTTPError("http://example.com", 404, "Not Found", None, None)
        with mock.patch.dict(os.environ, {"OPENWEATHER_API_KEY": "fake-key", "DEMO_MODE": "false"}):
            with mock.patch.object(climate, "_http_get_json", side_effect=err):
                status, body = climate.handle("NoSuchCityZZZ", f"Bearer {tok}", "AWS")
        self.assertEqual(status, 404)
        self.assertEqual(body["error"], "city_not_found")

    def test_lambda_handler_v2_and_health_and_options(self) -> None:
        tok = _make_token()
        health_resp = lambda_function.lambda_handler({"rawPath": "/health", "requestContext": {"http": {"method": "GET"}}}, None)
        self.assertEqual(health_resp["statusCode"], 200)
        self.assertEqual(json.loads(health_resp["body"])["provider"], "AWS")

        opt_resp = lambda_function.lambda_handler({"rawPath": "/climate", "requestContext": {"http": {"method": "OPTIONS"}}}, None)
        self.assertEqual(opt_resp["statusCode"], 204)

        event = {
            "rawPath": "/climate",
            "requestContext": {"http": {"method": "GET"}},
            "queryStringParameters": {"city": "Jaipur"},
            "headers": {"Authorization": f"Bearer {tok}"},
        }
        resp = lambda_function.lambda_handler(event, None)
        self.assertEqual(resp["statusCode"], 200)
        payload = json.loads(resp["body"])
        self.assertEqual(payload["provider"], "AWS")

    def test_azure_function_app_contract_with_stub(self) -> None:
        """Verify function_app.py imports cleanly and delegates properly to climate.handle."""
        azure_mod = types.ModuleType("azure")
        func_mod = types.ModuleType("azure.functions")

        class FakeAuthLevel:
            ANONYMOUS = "anonymous"

        class FakeHttpRequest:
            def __init__(self, method="GET", params=None, headers=None):
                self.method = method
                self.params = params or {}
                self.headers = headers or {}

        class FakeHttpResponse:
            def __init__(self, body, status_code=200, mimetype=None, headers=None):
                self.body = body
                self.status_code = status_code
                self.mimetype = mimetype
                self.headers = headers or {}

        class FakeFunctionApp:
            def __init__(self, http_auth_level=None):
                self.routes = {}

            def route(self, route, methods=None):
                def decorator(fn):
                    self.routes[route] = fn
                    return fn
                return decorator

        func_mod.AuthLevel = FakeAuthLevel
        func_mod.HttpRequest = FakeHttpRequest
        func_mod.HttpResponse = FakeHttpResponse
        func_mod.FunctionApp = FakeFunctionApp
        azure_mod.functions = func_mod

        with mock.patch.dict(sys.modules, {"azure": azure_mod, "azure.functions": func_mod}):
            sys.modules.pop("function_app", None)
            import function_app

            tok = _make_token()
            req = FakeHttpRequest("GET", params={"city": "Mumbai"}, headers={"authorization": f"Bearer {tok}"})
            resp = function_app.climate(req)
            self.assertEqual(resp.status_code, 200)
            body = json.loads(resp.body)
            self.assertEqual(body["provider"], "Azure")
            self.assertEqual(body["city"], "Mumbai")

            hresp = function_app.health(FakeHttpRequest("GET"))
            self.assertEqual(hresp.status_code, 200)
            self.assertEqual(json.loads(hresp.body)["status"], "ok")


if __name__ == "__main__":
    unittest.main()
