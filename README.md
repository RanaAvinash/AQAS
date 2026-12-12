# AQAS

AQAS is qualitative data analysis software for coding interviews, documents and other
qualitative data, with cases, memos, queries, visualizations and optional AI assistance.

This is an early skeleton. See the roadmap for what is planned and in what order.

## Run it

With Docker:

```bash
docker compose up --build
```

Then open http://localhost:8080.

For development, run the backend and frontend separately:

```bash
# Backend (http://localhost:8000, SQLite by default)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
uvicorn app.main:app --reload

# Frontend (http://localhost:5173, proxies /api to the backend)
cd frontend
npm install
npm run dev
```

## Test

```bash
cd backend && ruff check . && pytest
cd frontend && npm run typecheck && npm test
```

## Configuration

The backend reads `AQAS_`-prefixed environment variables (see `.env.example`):

| Variable | Default | Purpose |
| --- | --- | --- |
| `AQAS_DATABASE_URL` | `sqlite:///./aqas.db` | SQLite for single-user installs, or a `postgresql+psycopg://` URL |
| `AQAS_STORAGE_DIR` | `./storage` | Where original uploaded files are kept |
| `AQAS_MAX_UPLOAD_MB` | `50` | Largest file accepted for import |
| `AQAS_AI_ENABLED` | `false` | AI features run only when this is `true` and a key is set |
| `AQAS_ANTHROPIC_API_KEY` | empty | API key for AI features |

## Layout

- `backend/`: Python FastAPI service, SQLAlchemy models, pytest tests
- `frontend/`: React and TypeScript app built with Vite, Vitest tests
- `docker-compose.yml`: PostgreSQL, backend and frontend for local use
