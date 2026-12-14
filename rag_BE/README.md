# rag_BE: Insurellm RAG backend

| Folder | Contents |
| --- | --- |
| `backend_lambda/` | Everything that ships in the two Lambdas, plus the build scripts. |
| `backend_tests/` | Local tools: command-line ingest, search, ask, and the evaluation set and runner. |

## Building the Lambda zips

There are two Lambdas, and each has its own build script.

| Lambda | Script | Output | Handler |
| --- | --- | --- | --- |
| `insurellm-rag-ingest` | `build_lambda.ps1` | `backend_lambda/build/ingest-lambda.zip` | `lambda_ingest.handler` |
| `insurellm-rag-chat` | `build_chat.ps1` | `backend_lambda/build/chat-lambda.zip` | `run.sh` (Lambda Web Adapter) |

### Prerequisites (one-time setup)

- Windows with PowerShell.
- Python 3.13, available through the `py` launcher.
- Internet access, to reach PyPI and download the tokenizer.

Create the venv in `rag_BE` (not inside `backend_lambda`). Both folders share it.

```powershell
cd rag_BE
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The build scripts always use `rag_BE\.venv\Scripts\python.exe`, even when another venv is active.

### Build

```powershell
cd rag_BE\backend_lambda
.\build_lambda.ps1     # ingest Lambda
.\build_chat.ps1       # chat Lambda
```

If PowerShell refuses to run the scripts, run them this way instead:
`powershell -ExecutionPolicy Bypass -File .\build_chat.ps1`

Each build starts from a clean `build/` folder, which is gitignored. Each zip comes out at about 10 MB.

### What the scripts do

1. **Install Linux arm64 wheels for Python 3.13** with `pip --platform manylinux… --only-binary=:all:`. This works from Windows because pip downloads ready-built Linux packages instead of compiling anything.
   - Ingest bundles `openai` and `tiktoken`.
   - Chat bundles `fastapi`, `uvicorn`, `openai` and `tiktoken`.
   - `boto3` is not bundled, because the Lambda runtime already provides it.
2. **Copy the code**:
   - Ingest copies `ingest_core.py` and `lambda_ingest.py`.
   - Chat copies `app.py`, `pipeline.py`, `retrieval.py` and `ingest_core.py`.
3. **Chat only: write `run.sh`.** The Lambda Web Adapter runs this file to start uvicorn. It must use LF line endings and be executable, and `make_zip.py` sets the executable bit inside the zip.
4. **Bundle the tokenizer** (`cl100k_base`) into `tiktoken_cache/`. The code points `TIKTOKEN_CACHE_DIR` there, so the Lambda never downloads the tokenizer at run time.
5. **Zip** the package with the files at the root of the archive.

## Deploying

Upload the zip to its function. You can use the Lambda console (Code → Upload from → .zip file), or the CLI:

```powershell
aws lambda update-function-code --function-name insurellm-rag-ingest --zip-file fileb://build/ingest-lambda.zip --profile rag
aws lambda update-function-code --function-name insurellm-rag-chat   --zip-file fileb://build/chat-lambda.zip   --profile rag
```

Both functions run Python 3.13 on **arm64**. The zips contain arm64 binaries, so they will not run on an x86_64 function.

The rest of each function's setup is configured on the function, not in the zip. That covers the optional environment overrides (`DB_CLUSTER_ARN`, `DB_SECRET_ARN`, `KB_BUCKET`), the Web Adapter layer and the IAM roles. The OpenAI key is read from the Secrets Manager secret `insurellm-rag/openai`. It is never put in the zip. See `docs/RAG-design-decisions.pdf` (Resource inventory).

## Local tools

Run these from `rag_BE\backend_tests` with the same venv, for example:

```powershell
..\.venv\Scripts\python.exe ingest.py --local ..\..\knowledge-base --preview
..\.venv\Scripts\python.exe evaluate.py --help
```

They import the Lambda modules from `../backend_lambda` through `_lambda_path.py`.
