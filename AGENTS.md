# Rules
- Read docs/INTENT.md before proposing features.
- I am learning: explain the plan and wait before writing code.
- Small changes, one module at a time, each with a test.
- Never call a real LLM in tests. Never commit .env.
- Do not use langchain-experimental or langchain-community.
- Run: `uv run pytest` and `uv run ruff check .`