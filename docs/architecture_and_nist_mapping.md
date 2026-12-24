# Architecture & NIST SP 800-145 Mapping

## 1. Dual-Cloud Serverless Architecture

```text
                    +-------------------------------------+
                    |  GreenTech Dashboard (HTML/JS)      |
                    |  Primary -> Auto-Failover Logic     |
                    +------------------+------------------+
                                       |
              HTTPS + OAuth 2.0 Bearer JWT (HS256)
                 /                                   \
                v                                     v
   +---------------------------+         +---------------------------+
   | AWS API Gateway HTTP API  |         | Azure Functions HTTP App  |
   |  GET /climate, /health    |         | GET /api/climate, /health |
   +-------------+-------------+         +-------------+-------------+
                 |                                     |
                 v                                     v
   +---------------------------+         +---------------------------+
   | AWS Lambda (Python 3.12)  |         | Azure Functions (v2 Py)   |
   | lambda_function.py        |         | function_app.py           |
   +-------------+-------------+         +-------------+-------------+
                 \                                     /
                  +----------------+------------------+
                                   |
                                   v
                   +-------------------------------+
                   | Shared Core: climate.py       |
                   | - HS256 JWT / Bearer Auth     |
                   | - Input validation            |
                   | - Warm-cached CSV baseline    |
                   | - OpenWeatherMap + AQI fetch  |
                   | - Fallback + anomaly analysis |
                   +-------+---------------+-------+
                           |               |
                           v               v
             +-----------------+   +--------------------+
             | OpenWeatherMap  |   | Monthly Baselines  |
             | Live REST APIs  |   | CSV / S3 / Blob    |
             +-----------------+   +--------------------+
```

## 2. NIST SP 800-145 Cloud Characteristics Mapping

| NIST Characteristic | How This Prototype Demonstrates It |
|---|---|
| On-demand self-service | Function Apps and Lambda functions are provisioned via CLI/portal without manual server setup. |
| Broad network access | Standard HTTPS REST endpoints (`/climate`, `/health`) consumed by browser dashboards and Locust clients. |
| Resource pooling | Underlying compute is managed multi-tenant serverless infrastructure shared dynamically by AWS and Azure. |
| Rapid elasticity | Concurrency scales automatically during load-test ramps (10 → 50 → 100 → 250 virtual users) and scales to zero when idle. |
| Measured service | CloudWatch / Application Insights track invocation counts, duration, and errors on pay-per-execution billing. |

## 3. Service & Deployment Model

- **Service model:** FaaS / serverless compute (abstracted PaaS-adjacent execution layer) backed by managed object storage (Amazon S3 / Azure Blob Storage) and managed API ingress (API Gateway / Azure Functions HTTP trigger).
- **Deployment model:** Multi-cloud public deployment across AWS and Azure to eliminate single-provider vendor lock-in and support client-side failover.

## 4. Security Controls Implemented in Code

- **OAuth 2.0 / JWT validation (`climate.py`):** Constant-time HMAC-SHA256 verification (`hmac.compare_digest`), expiry (`exp`), not-before (`nbf`), issuer (`iss`), and audience (`aud`) checks.
- **Fail-closed default:** Unconfigured auth returns HTTP `500` unless `ALLOW_DEV_OPEN_AUTH=true` is explicitly set for local smoke tests.
- **Input validation:** Whitelist regex and 80-character cap on `city`.
- **No secrets in repo:** `.gitignore` blocks `.env` and `local.settings.json`; only `.example` templates are committed.

## 5. Benchmark Matrix (Populate After Running Locust)

Run `load_testing/run_tiers.sh` against both deployed endpoints and record observed metrics directly from `load_testing/results_*_stats.csv`:

| Concurrency Tier | AWS Avg Latency (ms) | AWS P95 (ms) | AWS RPS | AWS Error % | Azure Avg Latency (ms) | Azure P95 (ms) | Azure RPS | Azure Error % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 users | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV |
| 50 users | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV |
| 100 users | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV |
| 250 users | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV | Record from CSV |

## 6. Provider Trade-Off Discussion Points

- **Packaging & runtime simplicity:** Because `climate.py` uses Python 3.12 stdlib only, AWS Lambda deploys as a tiny zip with no dependency layer required; Azure Functions includes `azure-functions` in `requirements.txt`.
- **Routing:** Azure Functions Python v2 defaults to `/api/climate` and `/api/health` (configurable via `routePrefix` in `host.json`), while AWS HTTP API typically exposes `/climate` and `/health`.
- **Observability:** AWS pairs natively with CloudWatch Logs & Metrics; Azure pairs with Application Insights (configured in `host.json`).
- **Storage portability:** `PROVIDER_STORAGE_BACKEND` toggles between `local`, `s3`, and `azure_blob`, falling back to the bundled CSV if remote storage fails.
