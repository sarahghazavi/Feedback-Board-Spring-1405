# Feedback Board

A fullstack feedback tracker by **Sara Ghazavi**, built for the Fullstack Builder
Residency. Visitors submit feedback; an administrator reviews it and moves it
through `submitted`, `in_review`, and `resolved`.

[Live site](https://feedback.saragh.ir) · [API docs locally](http://127.0.0.1:8000/docs)

## Screenshots

![Public feedback form](screenshots/home.png)
![Admin login](screenshots/login.png)
![Admin dashboard](screenshots/dashboard.png)

## Stack and layout

- `backend/`: Python 3.11+, FastAPI, SQLAlchemy, SQLite, Pydantic.
- `frontend/`: Node 22+, Next.js, TypeScript, Tailwind CSS.
- `docker-compose.yml`: containers bound to localhost for use behind an HTTPS proxy.

## Run locally

From the repository root:

```sh
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements-test.txt
cp backend/.env.example backend/.env
```

Edit `backend/.env`: set your own `ADMIN_USERNAME` and a unique `ADMIN_PASSWORD`
of at least 12 characters. There are no default login credentials. The backend
loads this file relative to its working directory, so launch it from `backend/`:

```sh
cd backend
.venv/bin/uvicorn app.main:app --reload
```

In another terminal, from the repository root:

```sh
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

Open <http://localhost:3000>. The API runs at <http://127.0.0.1:8000>.
`FRONTEND_ORIGIN` must match the browser's frontend origin, including its port.
`NEXT_PUBLIC_API_URL` is embedded during the frontend build; rebuild after changing it.
Vazirmatn is bundled with its open font license, so builds do not need Google Fonts access.

## Docker

```sh
cp .env.example .env
# Edit .env and set your own admin username and password before continuing.
docker compose up --build
```

The SQLite database and sessions persist in the `feedback_data` volume. API and
frontend ports bind only to `127.0.0.1`; configure your HTTPS reverse proxy for
public access. Set `NEXT_PUBLIC_API_URL` to the browser-accessible API URL and
`FRONTEND_ORIGIN` to the public frontend origin before building for deployment.

## Admin sessions and upgrade notes

A successful login creates a separate random bearer token. Only its SHA-256
digest and expiry are stored in the database. Sessions expire after 3600 seconds
by default (`ADMIN_SESSION_TTL_SECONDS`, allowed range 60–86400). Logging out
revokes that session on the server. Other active sessions remain valid.

The browser keeps its token in `sessionStorage` and redirects to login on HTTP
401. Closing a tab clears its browser copy; the server copy expires on schedule.
Use HTTPS outside localhost. This remains a small, single-admin application;
it does not implement account recovery, multi-user roles, or login rate limiting.
Apply rate limiting at the reverse proxy for an Internet-facing deployment.

For an existing deployment, remove `ADMIN_TOKEN`, set explicit credentials, and
restart the backend. The additional session table is created automatically;
existing feedback rows are preserved. Previously issued static tokens stop
working and admins must log in again. Changing credentials does not revoke
already issued sessions; clear the `admin_sessions` table when rotating access
in response to a compromised credential.

## API

| Method | Path | Access / behavior |
| --- | --- | --- |
| GET | `/health` | Public health response |
| POST | `/feedback` | Public `{ "title": "...", "message": "..." }` |
| POST | `/auth/login` | Explicit username/password; returns `access_token`, `token_type`, `expires_in` |
| POST | `/auth/logout` | Bearer token; revokes current session, HTTP 204 |
| GET | `/feedback` | Bearer token; lists feedback |
| PATCH | `/feedback/{id}/status` | Bearer token; `{ "status": "in_review" }` |

Use `Authorization: Bearer <access_token>` for protected endpoints. Interactive
request/response schemas are available at `/docs`. Empty or whitespace-only
feedback and unknown statuses are rejected with HTTP 422.

## Checks

```sh
cd backend
.venv/bin/python -m unittest discover -s tests -v
cd ../frontend
npm ci
npm run lint
npm run build
```

The API suite uses an isolated SQLite database and test-only credentials. It
covers session uniqueness, digest storage, expiry, logout, rejection of the old
shared token, authorization, CORS, validation, and the feedback status lifecycle.
GitHub Actions runs it on Python 3.11 and 3.12 and checks frontend lint/build.
