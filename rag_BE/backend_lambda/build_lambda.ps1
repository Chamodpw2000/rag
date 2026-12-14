# Builds build\ingest-lambda.zip for the ingest Lambda (Python 3.13, arm64).
# Run from rag_BE\backend_lambda:   .\build_lambda.ps1   (uses rag_BE\.venv, whichever venv is active)
$ErrorActionPreference = "Stop"

$root  = $PSScriptRoot
$py    = Join-Path (Split-Path $root -Parent) ".venv\Scripts\python.exe"   # rag_BE\.venv, shared with backend_tests
if (-not (Test-Path $py)) { throw "venv not found at $py - create it in rag_BE first (py -3.13 -m venv .venv)" }
$build = Join-Path $root "build\ingest"
$pkg   = Join-Path $build "package"
$zip   = Join-Path $root "build\ingest-lambda.zip"

if (Test-Path $build) { Remove-Item -Recurse -Force $build }
if (Test-Path $zip) { Remove-Item -Force $zip }
New-Item -ItemType Directory -Force $pkg | Out-Null

Write-Host "1/4 Installing Linux arm64 packages for Python 3.13 ..."
# boto3/botocore are already part of the Lambda runtime, so only these two (and their deps) are bundled.
& $py -m pip install --quiet --target $pkg `
    --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 `
    --implementation cp --python-version 3.13 --only-binary=:all: `
    --index-url https://pypi.org/simple `
    openai tiktoken
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Write-Host "2/4 Copying code ..."
Copy-Item (Join-Path $root "ingest_core.py"), (Join-Path $root "lambda_ingest.py") $pkg

Write-Host "3/4 Bundling the tokenizer file (so Lambda never downloads it) ..."
$env:TIKTOKEN_CACHE_DIR = Join-Path $pkg "tiktoken_cache"
& $py -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
Remove-Item Env:\TIKTOKEN_CACHE_DIR
if ($LASTEXITCODE -ne 0) { throw "tokenizer download failed" }

Write-Host "4/4 Zipping ..."
Get-ChildItem $pkg -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
& $py -c "import shutil, sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2])" ($zip -replace '\.zip$', '') $pkg
if ($LASTEXITCODE -ne 0) { throw "zip failed" }

$sizeMb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host ""
Write-Host "Built $zip ($sizeMb MB)"
