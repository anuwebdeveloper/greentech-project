"""Locust load test for GreenTech Analytics multi-cloud climate endpoints.

Example:
    export API_BEARER_TOKEN="<your-jwt-or-token>"
    export CLIMATE_ROUTE="/climate"         # Use "/api/climate" for Azure Functions
    export HEALTH_ROUTE="/health"           # Use "/api/health" for Azure Functions
    locust -f load_testing/locustfile.py --host https://your-endpoint.example.com --headless -u 50 -r 10 -t 1m
"""

from __future__ import annotations

import os
import random
from locust import HttpUser, between, task

CITIES = ["Jaipur", "Delhi", "Mumbai", "Bengaluru", "Chennai", "London", "New York", "Tokyo"]
CLIMATE_ROUTE = os.getenv("CLIMATE_ROUTE", "/api/climate")
HEALTH_ROUTE = os.getenv("HEALTH_ROUTE", "/api/health")
TOKEN = os.getenv("API_BEARER_TOKEN", "").strip()


class ClimateApiUser(HttpUser):
    wait_time = between(0.2, 1.0)

    def _headers(self) -> dict[str, str]:
        if TOKEN:
            return {"Authorization": f"Bearer {TOKEN}"}
        return {}

    @task(5)
    def fetch_city_climate(self) -> None:
        city = random.choice(CITIES)
        with self.client.get(
            f"{CLIMATE_ROUTE}?city={city}",
            headers=self._headers(),
            name="GET /climate?city=[city]",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            elif resp.status_code == 401 and not TOKEN:
                resp.failure("401 Unauthorized — set API_BEARER_TOKEN env var before running Locust.")
            else:
                resp.failure(f"HTTP {resp.status_code}: {resp.text[:140]}")

    @task(1)
    def check_health(self) -> None:
        with self.client.get(
            HEALTH_ROUTE,
            name="GET /health",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"Health HTTP {resp.status_code}")
