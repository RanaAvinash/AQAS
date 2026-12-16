# AQAS

AQAS is qualitative data analysis software for coding interviews, documents and other
qualitative data, with cases, memos, queries, visualizations and optional AI assistance.

**New to AQAS? Read the [user guide](docs/user-guide.md).**

## Install and run on your computer

On Windows, the easiest way is `AQAS-Setup-<version>.exe` from the Releases page, built by the
`Windows installer` workflow (`packaging/windows/`). It bundles everything.

Otherwise you need Python 3.12+ and Node.js 20+. From the AQAS folder:

```bash
scripts/install.sh            # Windows: double-click scripts\install.bat
scripts/start.sh              # Windows: double-click scripts\start.bat
```

AQAS opens at http://localhost:8765 and saves projects in `~/AQAS`. Add
`--with-transcription` to the install command to transcribe recordings locally. See the
[user guide](docs/user-guide.md) for options and troubleshooting.

## Run with Docker

For a PostgreSQL-backed setup:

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
| `AQAS_MAX_MEDIA_MB` | `2048` | Largest audio or video file accepted |
| `AQAS_WHISPER_MODEL` | `small` | Whisper model for local transcription |
| `AQAS_WEB_DIR` | `frontend/dist` | Built web app the backend serves |
| `AQAS_HOME` | `~/AQAS` | Data folder used by `aqas` / `scripts/start` |

`scripts/start` (the `aqas` command) puts the database and files in the data folder unless
`AQAS_DATABASE_URL` or `AQAS_STORAGE_DIR` is set, and also reads a `.env` file there.

## Layout

- `backend/`: Python FastAPI service, SQLAlchemy models, pytest tests
- `frontend/`: React and TypeScript app built with Vite, Vitest tests
- `scripts/`: installer and start scripts for Windows, macOS and Linux
- `docs/user-guide.md`: guide for researchers using AQAS
- `docker-compose.yml`: PostgreSQL, backend and frontend for local use
