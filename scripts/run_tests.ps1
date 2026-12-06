$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$env:PATH = [Environment]::GetEnvironmentVariable("PATH", "User") + ";" +
    [Environment]::GetEnvironmentVariable("PATH", "Machine")

Write-Host "Running unit tests..." -ForegroundColor Cyan
uv run pytest tests/customer_support -q

Write-Host "单元测试已完成。真实 DeepSeek 验收请在页面中手动执行。"
