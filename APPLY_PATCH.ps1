$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = (Get-Location).Path
$source = Join-Path $root "src"
if (-not (Test-Path (Join-Path $repo "src/rag/ingestion"))) {
    throw "Run this script from the root of the cloned rag-system repository."
}
$target = Join-Path $repo "src/rag/ingestion/parsers.py"
if (Test-Path $target) {
    Copy-Item $target "$target.bak" -Force
}
Copy-Item (Join-Path $source "rag/ingestion/parsers.py") $target -Force
New-Item -ItemType Directory -Force (Join-Path $repo "scripts") | Out-Null
New-Item -ItemType Directory -Force (Join-Path $repo "tests") | Out-Null
Copy-Item (Join-Path $root "scripts/check_ingest_env.py") (Join-Path $repo "scripts/check_ingest_env.py") -Force
Copy-Item (Join-Path $root "tests/test_adaptive_parsers.py") (Join-Path $repo "tests/test_adaptive_parsers.py") -Force
Write-Host "Adaptive ingestion overlay applied. Original parser backed up as parsers.py.bak."
