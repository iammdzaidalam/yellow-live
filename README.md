# Live build

Core:
Entities:
Methods / endpoints:
The hard rule:
Skipping:

## Run
uv run --with fastapi --with uvicorn --with pytest --with httpx python -m pytest -q
uv run --with fastapi --with uvicorn --with httpx uvicorn api:app --reload
