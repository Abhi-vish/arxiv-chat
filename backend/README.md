# Backend

FastAPI backend for arXiv paper ingestion and Gemini/OpenAI-powered Q&A.

## Setup

Requirements:

- Python 3.15+
- [uv](https://docs.astral.sh/uv/)
- An API key for the selected LLM provider (Gemini or OpenAI)

From this directory:

```powershell
uv sync
Copy-Item .env.example .env
```

Set `LLM_PROVIDER` to `gemini` or `openai` and provide the matching API key in
`.env`, then start the API:

```powershell
uv run uvicorn src.main:create_app --factory --reload --host 127.0.0.1 --port 8000
```

The API docs are available at http://127.0.0.1:8000/docs.

Run tests:

```powershell
$env:PYTHONPATH = (Get-Location).Parent.Path
uv run pytest
```