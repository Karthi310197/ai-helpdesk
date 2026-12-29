# AI Helpdesk

[![CI](https://github.com/Karthi310197/ai-helpdesk/actions/workflows/ci.yml/badge.svg)](https://github.com/Karthi310197/ai-helpdesk/actions/workflows/ci.yml)

An IT service desk with AI built in. Users get a suggested fix before they raise a ticket, new
tickets are triaged automatically, and agents can find how similar problems were solved before.
The AI runs on a local model through [Ollama](https://ollama.com), so there are no per-request fees.

![Ticket queue](docs/screenshots/queue.png)

## Features

**For users**

- **Get help:** describe a problem and get steps from the knowledge base before opening a ticket
- Raise tickets with screenshots, follow the conversation and get email updates

**For agents**

- Queues for all open, mine, my groups, unassigned, at risk and breached
- AI triage (summary, category, priority) and AI-drafted replies that an agent reviews before sending
- Similar resolved tickets, with the fix that was used
- Interactions: log phone calls and emails, then turn them into incidents
- Problems and changes, with approval by a second admin for changes that need it
- Write a knowledge article from a resolved ticket

**For admins**

- Users, roles and assignment groups
- Publish knowledge articles written by agents
- Dashboard and Excel export

**Service levels**

- A target for each priority: urgent 4 business hours, high 1 day, medium 2 days, low 5 days
- Counts business hours only, skips holidays and pauses while waiting for the user
- Warns before a breach and escalates after one

## Screenshots

| Get help | Ticket with similar fixes |
|---|---|
| ![Get help](docs/screenshots/get-help.png) | ![Ticket](docs/screenshots/ticket.png) |

| Dashboard | Knowledge base |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Knowledge base](docs/screenshots/knowledge.png) |

*All people and tickets shown are demo data.*

## Architecture

```mermaid
flowchart LR
    B["Browser<br/>React + TypeScript"] -->|REST + JWT| A[FastAPI]
    A --> D[("PostgreSQL<br/>+ pgvector")]
    A -->|triage, search, drafts| O["Ollama<br/>local models"]
    D --> W[Worker]
    W --> M[Email]
    W --> H[Webhook]
```

- **Self-service search (RAG):** articles are stored with embeddings in pgvector. A question is
  matched against published articles, and the answer is based on what was found.
- **Reliable notifications:** events are saved in the same database transaction as the ticket
  change (the outbox pattern). A separate worker delivers them and retries on failure.
- **Careful AI:** output must match a fixed schema, the model cannot set "urgent" by itself, and
  low-confidence results change nothing.

## Tech stack

| Layer | Tools |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 16 with pgvector |
| Frontend | React, TypeScript, Vite |
| AI | Ollama: `qwen2.5:3b` for text, `nomic-embed-text` for search |
| Tooling | Docker Compose, uv, ruff, pytest, GitHub Actions |

## Run it locally

You need Docker, Node 22 and a few GB of disk space for the models. Running the tests also needs
[uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Karthi310197/ai-helpdesk.git
cd ai-helpdesk
cp .env.example .env
cp frontend/.env.example frontend/.env

docker compose up -d --build
docker compose exec ollama ollama pull qwen2.5:3b
docker compose exec ollama ollama pull nomic-embed-text

docker compose exec api alembic upgrade head
docker compose exec api python -m scripts.seed              # demo accounts
docker compose exec api python -m scripts.seed_taxonomy     # departments and categories
docker compose exec api python -m scripts.seed_holidays     # from backend/data/holidays.json
docker compose exec api python -m scripts.import_articles   # knowledge base
docker compose exec api python -m scripts.seed_demo_data    # optional sample tickets

cd frontend
npm ci
npm run dev
```

| Address | What it is |
|---|---|
| http://localhost:5173 | The app |
| http://localhost:8000/docs | API documentation |
| http://localhost:8025 | Test inbox for the emails the app sends |

Demo accounts are `admin@example.com`, `agent@example.com` and `user@example.com`, all with the
password `ChangeMe123!`. They are for local use only.

## Tests

The backend tests need their own PostgreSQL database. The one in Docker Compose works:

```bash
docker compose exec db createdb -U helpdesk helpdesk_test
cd backend
TEST_DATABASE_URL=postgresql+psycopg2://helpdesk:helpdesk@localhost:5433/helpdesk_test uv run pytest
```

Every push runs linting, the backend tests and the frontend build in GitHub Actions.

## Security

Role-based access, bcrypt password hashing, login rate limits, signed webhooks and re-encoded image
uploads. [docs/security.md](docs/security.md) lists the measures and the known limitations.

## Status and next steps

The app runs locally. Planned:

- Deploy with HTTPS: [on a home PC](docs/deployment-home.md) or [on Oracle Cloud](docs/deployment.md)
- Microsoft 365: create tickets from a shared mailbox, and send email through Microsoft Graph
- An Active Directory lab synced to Microsoft Entra ID

The app can already send ticket events to a webhook. [Power Automate flows](docs/power-automate/README.md)
for it are designed but have not been run against a Microsoft 365 tenant.
