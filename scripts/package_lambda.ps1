param(
    [string]$Out = "lambda_deployment.zip"
)
$ErrorActionPreference = "Stop"
if (Test-Path $Out) { Remove-Item $Out -Force }
$Stage = Join-Path $env:TEMP ("greentech_lambda_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path "$Stage\data" | Out-Null
Copy-Item "lambda_function.py" "$Stage\"
Copy-Item "climate.py" "$Stage\"
Copy-Item "data\climate_baselines.csv" "$Stage\data\"
Compress-Archive -Path "$Stage\*" -DestinationPath $Out -Force
Remove-Item $Stage -Recurse -Force
Write-Host "Created $Out (Python 3.12 stdlib-only AWS Lambda package)."
