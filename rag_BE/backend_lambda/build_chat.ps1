# Builds build\chat-lambda.zip for the chat API Lambda (Python 3.13, arm64, Lambda Web Adapter).
# Run from rag_BE\backend_lambda:   .\build_chat.ps1   (uses rag_BE\.venv, whichever venv is active)
$ErrorActionPreference = "Stop"

$root  = $PSScriptRoot
# Always use this project's venv, whichever venv happens to be active in the terminal.
$py    = Join-Path (Split-Path $root -Parent) ".venv\Scripts\python.exe"   # rag_BE\.venv, shared with backend_tests
if (-not (Test-Path $py)) { throw "venv not found at $py - create it in rag_BE first (py -3.13 -m venv .venv)" }
$build = Join-Path $root "build\chat"
$pkg   = Join-Path $build "package"
$zip   = Join-Path $root "build\chat-lambda.zip"

if (Test-Path $build) { Remove-Item -Recurse -Force $build }
if (Test-Path $zip) { Remove-Item -Force $zip }
New-Item -ItemType Directory -Force $pkg | Out-Null

Write-Host "1/5 Installing Linux arm64 packages for Python 3.13 ..."
# boto3/botocore are already part of the Lambda runtime, so they are not bundled.
& $py -m pip install --quiet --target $pkg `
    --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 `
    --implementation cp --python-version 3.13 --only-binary=:all: `
    --index-url https://pypi.org/simple `
    fastapi uvicorn openai tiktoken
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Write-Host "2/5 Copying code ..."
foreach ($f in "app.py", "pipeline.py", "retrieval.py", "ingest_core.py") {
    Copy-Item (Join-Path $root $f) $pkg
}

Write-Host "3/5 Writing run.sh (how the Web Adapter starts the app) ..."
# Must use Linux line endings (LF) and be executable (set by make_zip.py).
$runSh = "#!/bin/bash`n" +
         "PATH=`$PATH:`$LAMBDA_TASK_ROOT/bin PYTHONPATH=`$PYTHONPATH:/opt/python:`$LAMBDA_RUNTIME_DIR " +
         "exec python -m uvicorn --host 127.0.0.1 --port=`${PORT:-8080} app:app`n"
[IO.File]::WriteAllText((Join-Path $pkg "run.sh"), $runSh)

Write-Host "4/5 Bundling the tokenizer file ..."
$env:TIKTOKEN_CACHE_DIR = Join-Path $pkg "tiktoken_cache"
& $py -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
Remove-Item Env:\TIKTOKEN_CACHE_DIR
if ($LASTEXITCODE -ne 0) { throw "tokenizer download failed" }

Write-Host "5/5 Zipping (run.sh marked executable) ..."
Get-ChildItem $pkg -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
& $py (Join-Path $root "make_zip.py") $pkg $zip run.sh
if ($LASTEXITCODE -ne 0) { throw "zip failed" }

$sizeMb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host ""
Write-Host "Built $zip ($sizeMb MB)"
