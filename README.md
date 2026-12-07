# Cortex

A Codebase Ownership & Bus-Factor Risk Dashboard.

Cortex mines a team's git history to identify and visualize "bus-factor" risk — the risk that knowledge about a critical part of a codebase is concentrated in too few people.

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React + Vite, Recharts/D3 |
| API | FastAPI (Python) |
| Backend Services | Python (GitPython / PyDriller) |
| Database | PostgreSQL |
| AI | Hosted LLM API (score explainer only) |

## Project Structure

```
src/
├── api/                    # FastAPI application
│   ├── routes/             # Route handlers (one file per resource)
│   ├── schemas/            # Pydantic request/response models
│   └── deps/               # Shared dependencies (auth, db session, etc.)
│
├── services/
│   ├── ingestion/          # Clone/pull repos & parse commit metadata   [Krishna]
│   ├── scoring/            # Ownership & risk-score computation         [Shared]
│   └── alerting/           # Email/Slack digest for high-risk files     [Muhammad]
│
├── db/
│   ├── models/             # SQLAlchemy / ORM models
│   └── repositories/       # Data-access layer (repository pattern)
│
├── ai/                     # Stateless LLM explainer service
│
├── frontend/
│   └── src/
│       ├── components/
│       │   ├── auth/       # OAuth & repo-URL input components          [Josh]
│       │   ├── dashboard/  # Heatmap & file-list components             [Hardeep]
│       │   └── common/     # Shared UI (buttons, layout, etc.)
│       ├── hooks/          # Custom React hooks
│       ├── services/       # API client / fetch helpers
│       └── pages/          # Top-level route pages
│
└── tests/
    ├── unit/
    └── integration/
```

## MVP Issue Ownership

| Owner | GitHub Issue | Primary Folders |
|-------|-------------|-----------------|
| **Josh** | GitHub OAuth / repo URL connection | `src/api/routes/`, `src/api/deps/`, `src/frontend/src/components/auth/`, `src/frontend/src/pages/` |
| **Krishna** | History ingestion (clone, parse, store) | `src/services/ingestion/`, `src/db/models/`, `src/db/repositories/` |
| **Hardeep** | Heatmap dashboard (v1) | `src/frontend/src/components/dashboard/`, `src/frontend/src/hooks/`, `src/frontend/src/services/` |
| **Muhammad** | High-risk file alerting / digest | `src/services/alerting/`, `src/api/routes/` |

> Each person works primarily in their listed folders. Shared code (DB models, schemas, scoring) should be coordinated via PR reviews.

## Getting Started

```bash
# Clone the repo
git clone <repo-url>
cd Cortex

# Backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn src.main:app --reload

# Frontend
cd src/frontend
npm install
npm run dev
```

## PDF export

"Export PDF" in a repo's header downloads a printable risk report. The backend
prints the frontend's report page (`/repos/<id>/report`) with headless Chromium,
so:

- The frontend must be running at `FRONTEND_URL` (default `http://localhost:5173`).
- A Chromium-based browser is needed on the server. Chrome or Edge is used if
  installed; otherwise run `python -m playwright install chromium` once.
- Without one, `GET /api/repos/<id>/report.pdf` returns 503 and the button
  falls back to the browser's print dialog ("Save as PDF"), using the same page.

## Slack integration

Slack channels can be connected to ingested repos under the "Alerts" tab in the sidebar. This will send digests containing newly high-risk files into the designated Slack channel when the repo is re-analyzed, which happens nightly at 3:00 AM UTC (10:00 PM EST) or at will by an authorized user. Only the user who has created the channel connection can remove it.

How to set up:
1. [In Slack, create an incoming webhook for a test channel](https://api.slack.com/messaging/webhooks) (one Slack app per workspace is enough).
2. Sign in, open a repo's **Alerts** tab, and connect the channel by inputting the webhook and the channel's name. The "now watching" summary should arrive with the new connection.
3. Send a test message to verify Cortex can communicate with the webhook.

## Development Guidelines

- **Branch naming**: `feature/<issue-short-name>` (e.g. `feature/github-oauth`, `feature/history-ingestion`)
- **PRs**: Always open a PR to `main`. At least one teammate reviews before merge.
- **Commits**: Use conventional commits (`feat:`, `fix:`, `docs:`, etc.)
- **Conflicts**: Stay in your assigned folders to minimize merge conflicts.

## Auth setup (first run)

1. Register a GitHub App at https://github.com/settings/apps/new
   - Redirect URI: http://localhost:8000/api/auth/github/callback
     (Use `localhost`, not `127.0.0.1` — browsers treat them as different cookie hosts.)
   - Check "Request user authorization (OAuth) during installation"
   - Uncheck Webhook -> Active
   - Repository permissions -> Contents: Read-only
2. Copy the Client ID; generate a Client secret.
3. `cp .env.example .env` and paste both values (and keep `GITHUB_CALLBACK_URL` as above).
4. `uvicorn src.main:app --reload`
5. Open the app at http://localhost:5173 (not http://127.0.0.1:5173).
