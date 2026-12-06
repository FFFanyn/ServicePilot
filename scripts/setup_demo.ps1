$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$env:PATH = [Environment]::GetEnvironmentVariable("PATH", "User") + ";" +
    [Environment]::GetEnvironmentVariable("PATH", "Machine")

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "uv was not found. Run: winget install --id astral-sh.uv -e"
}

Write-Host "[1/5] Installing the project Python and dependencies..." -ForegroundColor Cyan
uv python install 3.12
uv sync --frozen

Write-Host "[2/5] Creating the DeepSeek configuration..." -ForegroundColor Cyan
if (-not (Test-Path ".env")) {
    Copy-Item -LiteralPath ".env.deepseek.example" -Destination ".env"
    throw "请在 .env 中填写 DEEPSEEK_API_KEY，然后重新运行。"
}

Write-Host "[3/5] Initializing the demonstration order database..." -ForegroundColor Cyan
$env:PYTHONPATH = "src"
uv run python -c "from dotenv import load_dotenv; load_dotenv('.env'); import os, runpy; runpy.run_path('scripts/init_mysql.py', run_name='__main__') if os.getenv('BUSINESS_DATABASE_TYPE', 'sqlite').lower() == 'mysql' else print(__import__('customer_support.store', fromlist=['initialize_database']).initialize_database())"
if ($LASTEXITCODE -ne 0) { throw "Business database initialization failed." }

Write-Host "[4/5] Building and evaluating the local RAG index..." -ForegroundColor Cyan
Write-Host "The first run downloads a Chinese embedding model of about 90 MB."
uv run python scripts/evaluate_rag.py

Write-Host "[5/5] Running core automated tests..." -ForegroundColor Cyan
uv run pytest tests/customer_support -q

Write-Host ""
Write-Host "Setup complete. Next run: .\scripts\start_demo.ps1" -ForegroundColor Green
