# GreenTech Analytics — Multi-Cloud Climate Data Processing Service

Dual-cloud serverless prototype built around a single shared Python 3.12 module (`climate.py`), deployed identically to **Azure Functions (Python v2)** and **AWS Lambda**, complete with OAuth 2.0 Bearer/JWT validation, live OpenWeatherMap + optional Air Pollution integration, historical monthly baseline anomaly tracking, graceful fallback handling, a static **HTML/Tailwind/Vanilla JS dashboard**, **Locust load-test suite**, and **offline unit tests**.

## Project Layout

```text
greentech-climate-multicloud/
├── climate.py                        # Shared handler: handle(city, auth_header, provider) -> (status, body)
├── function_app.py                   # Azure Functions Python v2 (/api/climate, /api/health, CORS OPTIONS)
├── lambda_function.py                # AWS Lambda Python 3.12 handler (HTTP API v2 & REST API v1)
├── host.json                         # Azure Functions host config (Application Insights + Extension Bundle)
├── requirements.txt                  # Azure Functions runtime dependency
├── requirements-dev.txt              # Adds Locust for load testing
├── local.settings.example.json       # Template for Azure Functions Core Tools
├── .env.example                      # Environment variable reference
├── data/
│   └── climate_baselines.csv         # 96 illustrative sample rows (8 cities × 12 months, Kaggle-compatible schema)
├── dashboard/
│   ├── index.html                    # Zero-build HTML5 + Tailwind CDN dashboard with Demo Preview mode
│   ├── app.js                        # Failover logic, provider comparison bars, session-only token storage
│   └── styles.css                    # Minimal custom utility styles
├── load_testing/
│   ├── locustfile.py                 # Weighted tasks: /climate (5x) and /health (1x)
│   └── run_tiers.sh                  # Runs 10 / 50 / 100 / 250 user tiers and exports CSV + HTML reports
├── scripts/
│   ├── generate_token.py             # Mints signed HS256 JWT Bearer tokens for testing
│   ├── import_kaggle_csv.py          # Converts a Kaggle CSV into data/climate_baselines.csv schema
│   ├── package_lambda.sh             # Builds lambda_deployment.zip (Linux/macOS)
│   └── package_lambda.ps1            # Builds lambda_deployment.zip (Windows PowerShell)
├── tests/
│   └── test_climate.py               # Offline unittest suite (runs with stdlib only)
└── docs/
    └── architecture_and_nist_mapping.md
```

> **Note on `data/climate_baselines.csv`:** The bundled CSV contains illustrative seasonal sample values (`source_tag=sample_synthetic_baseline`) so the prototype runs out of the box. Replace it using `scripts/import_kaggle_csv.py` if you want historical averages computed directly from a downloaded Kaggle CSV.

## 1. Run Offline Tests Immediately

No cloud account or API key required:

```bash
python3 -m unittest discover -s tests -v
```

Generate a test HS256 JWT:

```bash
python3 scripts/generate_token.py --secret "replace-with-long-random-secret-at-least-32-chars"
```

## 2. Open the Dashboard

Open `dashboard/index.html` directly in a browser (or serve it with `python3 -m http.server 8080 --directory dashboard`).
- **Demo Preview** is enabled by default so you can immediately test city lookups, anomaly cards, dual-cloud comparison, and **Simulate primary outage** failover before deploying.
- Uncheck Demo Preview and enter your deployed AWS Lambda & Azure Functions URLs + Bearer token to test live multi-cloud calls.

## 3. Deploy to Azure Functions (Python 3.12, v2 Model)

1. Copy `local.settings.example.json` to `local.settings.json` and fill in `JWT_SECRET` (and `OPENWEATHER_API_KEY` + `DEMO_MODE=false` for live weather).
2. Run locally with Azure Functions Core Tools:
   ```bash
   func start
   ```
   Endpoints: `GET http://localhost:7071/api/health` and `GET http://localhost:7071/api/climate?city=Jaipur`
3. Deploy via Azure CLI / Core Tools (after `az login` and creating a Python 3.12 Linux Function App):
   ```bash
   func azure functionapp publish <YOUR_FUNCTION_APP_NAME>
   ```
   Set app settings (`JWT_SECRET`, `JWT_ISSUER`, `JWT_AUDIENCE`, `OPENWEATHER_API_KEY`, `DEMO_MODE`) in the Azure Function App Configuration blade or via `az functionapp config appsettings set`.

## 4. Deploy to AWS Lambda (Python 3.12)

1. Package the stdlib-only deployment zip:
   - Linux/macOS: `bash scripts/package_lambda.sh`
   - Windows PowerShell: `.\scripts\package_lambda.ps1`
2. Create a Python 3.12 Lambda function with handler `lambda_function.lambda_handler` and upload `lambda_deployment.zip`.
3. Configure environment variables (`JWT_SECRET`, `JWT_ISSUER`, `JWT_AUDIENCE`, `OPENWEATHER_API_KEY`, `DEMO_MODE`).
4. Attach an **API Gateway HTTP API** with routes:
   - `GET /climate`
   - `GET /health`
   - `OPTIONS /{proxy+}` (or enable CORS directly in API Gateway)

## 5. Run Locust Load Tests (4 Concurrency Tiers)

```bash
pip install -r requirements-dev.txt
export API_BEARER_TOKEN="$(python3 scripts/generate_token.py --secret "$JWT_SECRET")"

bash load_testing/run_tiers.sh aws "https://<api-id>.execute-api.<region>.amazonaws.com" "/climate" "/health"
bash load_testing/run_tiers.sh azure "https://<app-name>.azurewebsites.net" "/api/climate" "/api/health"
```
