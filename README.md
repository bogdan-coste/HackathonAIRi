# Running and Developing the Application

## Backend API (FastAPI)

The backend lives in `src/hackathon/api/` and stores accounts in SQLite.

Start it locally with `uv`:

```bash
uv run uvicorn hackathon.api.main:app --reload --port 8000
```

- Interactive docs: <http://localhost:8000/docs>
- OpenAPI schema: <http://localhost:8000/openapi.json>
- Health check: <http://localhost:8000/health>

### Signup

`POST /auth/signup` accepts the following JSON body and returns `201` with the
created profile (never the password hash):

```json
{
  "full_name": "Ion Popescu",
  "cnp": "1900101123457",
  "id_document_series": "RR",
  "id_document_number": "123456",
  "address": "Str. Florilor 12, ap. 3, Cluj-Napoca, Cluj",
  "date_of_birth": "1990-01-01",
  "email": "ion.popescu@example.com",
  "phone": "+40712345678",
  "username": "ionpopescu",
  "password": "Parola12345"
}
```

Validation performed at signup:

- CNP must contain exactly 13 digits; the check digit is not enforced.
- `date_of_birth` is used to enforce the age rule and cannot be in the future.
- Signups are rejected below `MINIMUM_SIGNUP_AGE` (default `18`).
- Username, email, phone, CNP, and identity document must be unique.
- Passwords are stored as PBKDF2-HMAC-SHA256 hashes with a random salt.

### Login and sessions

```bash
curl -X POST http://localhost:8000/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username": "ionpopescu", "password": "Parola12345"}'
```

The response contains an opaque `access_token` (stored hashed in SQLite) and
its expiry. Send it as `Authorization: Bearer <token>` to:

- `GET /auth/me` — current user profile.
- `POST /auth/logout` — invalidate the current session (`204`).

`username` in the login payload also accepts the account's email address.

### Shared data model

The SQLite database contains the common tables used by every module:

- **`User`** — `id`, `email`, `name`, `birthDate`, `branch`, `createdAt`, plus
  the authentication/identity fields (`username`, `phone`, `password_hash`,
  `cnp`, identity document, address, `is_minor`).
- **`UserRole`** — `id`, `userId`, `role`, `branch`. An empty `branch` means the
  role applies to all branches; otherwise it applies to that one branch. A user
  can have several roles.
- **`AuditLog`** — `id`, `actorId`, `action`, `entity`, `entityId`, `details`
  (JSON), `createdAt`.
- **`PointTransaction`** — `id`, `userId`, `points`, `reason`, `source`,
  `sourceId`, `idempotencyKey`, `createdAt`. Nothing is deleted; negative
  points represent a cancellation.

Branches: `BUCURESTI`, `CLUJ_NAPOCA`, `TIMISOARA`, `PITESTI`, `BUZAU`.

Roles: `ADMIN`, `COORDONATOR_FILIALA`, `RESPONSABIL_VOLUNTARI`, `FINANCIAR`,
`EDITOR_CURS`, `EDITOR_STIRI`, `STAFF_EVENIMENT`, `VOLUNTAR`, `PARTICIPANT`.

`awardPoints` is implemented as `award_points(...)` in
`src/hackathon/api/domain.py`. It inserts through `PointTransaction` with
`ON CONFLICT(idempotencyKey) DO NOTHING`, so replaying the same action never
awards points twice. New signups receive the `VOLUNTAR` role by default.

Seed the demo accounts (one per role, plus 15- and 17-year-old minors):

```bash
uv run python -m hackathon.api.seed
```

All seeded users use addresses under `@example.com` and the password
`Parola12345`. The seed is idempotent.

Role, audit, and points endpoints (`ADMIN` unless noted):

- `GET /admin/users`
- `POST /admin/users/{user_id}/roles`
- `DELETE /admin/users/{user_id}/roles/{role_id}`
- `GET /admin/audit-logs`
- `POST /admin/points`
- `GET /points/me` and `GET /points/me/balance` (any authenticated user)

### Chat

`POST /chat` uses the same bearer token and accepts the conversation history:

```bash
curl -X POST http://localhost:8000/chat \
  -H 'Authorization: Bearer <token>' \
  -H 'Content-Type: application/json' \
  -d '{"messages": [{"role": "user", "content": "How do I sign up?"}]}'
```

The backend generates the reply with DeepSeek or Anthropic when a key is
configured, otherwise it returns local fallback answers. The Streamlit
frontend calls this endpoint on every message with the stored session token.
The token only authorizes the request: user profile fields (name, CNP, email,
phone, address) are never read or sent to the language model. Only the
conversation messages are forwarded.

### LangSmith tracing

The prompt and model are composed with a LangChain LCEL chain
(`ChatPromptTemplate` → chat model → `StrOutputParser`) in
`src/hackathon/chatbot.py`. With tracing enabled, LangSmith records the exact
formatted system prompt, the conversation history, the model call, and the
parsed output. Run metadata contains only the provider name — never profile
data.

| Variable | Purpose |
| --- | --- |
| `LANGSMITH_TRACING` | Set to `true` to enable tracing. |
| `LANGSMITH_API_KEY` | LangSmith API key. |
| `LANGSMITH_PROJECT` | Project name, e.g. `rospin-hackathon`. |
| `LANGSMITH_ENDPOINT` | Optional LangSmith endpoint (self-hosted or regional). |

Legacy `LANGCHAIN_TRACING_V2`, `LANGCHAIN_API_KEY`, and `LANGCHAIN_PROJECT`
are also honored. Values can live in `.env`; they are loaded before the chain
is invoked.

### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_PATH` | `data/hackathon.db` | SQLite file location. |
| `SESSION_TTL_DAYS` | `7` | Bearer token lifetime in days. |
| `MINIMUM_SIGNUP_AGE` | `18` | Minimum age for signup; `0` disables the check. |
| `ALLOWED_ORIGINS` | `*` | Comma-separated CORS origins. |

### Streamlit frontend

`app.py` renders the signup/login screens and, once authenticated, a landing
page with the ROSPIN chatbot. Start the backend first, then run:

```bash
uv run streamlit run app.py
```

The frontend calls `http://localhost:8000` by default; override it with
`API_URL`. Each chat message is sent to `POST /chat` with the
`Authorization: Bearer <token>` header, so the backend authenticates the
session and generates the reply. The chatbot uses DeepSeek or Anthropic when a
key is available in the backend's environment (or `.env`). Without a key it
answers common onboarding questions locally.

| Variable | Purpose |
| --- | --- |
| `API_URL` | Backend base URL used by Streamlit (default `http://localhost:8000`). |
| `DEEPSEEK_API_KEY` | Enables DeepSeek chat; optional `DEEPSEEK_MODEL` (default `deepseek-chat`). |
| `ANTHROPIC_API_KEY` | Enables Anthropic chat; optional `ANTHROPIC_MODEL` (default `claude-sonnet-4-5`). |

### Find a user by token

`src/hackathon/find_user.py` resolves a raw session token to its account by
querying SQLite directly.

```python
from hackathon.find_user import find_user_by_token

user = find_user_by_token("<token>")
if user is None:
    print("unknown or expired token")
else:
    print(user["username"], user["full_name"])
```

The database defaults to `DATABASE_PATH` (`data/hackathon.db`). Pass
`database_path=` to override it, or `include_expired=True` to match expired
sessions too. The returned dict contains the profile fields and
`session_expires_at`, but never the password hash.

The file can also be executed directly with the token as its argument:

```bash
uv run python -m hackathon.find_user <token>
# or
uv run python src/hackathon/find_user.py <token>
```

It prints the user as JSON and exits with `1` if no user matches.

## Development Setup

For development, keep both of the following available:

- **A local `.venv`**, managed by `uv`, for running the app and development tools on your machine.
- **A Docker image**, built from the repository, for testing the app in a container before sharing changes.

The Docker Image is not required to edit or commit code, but rebuilding and testing it helps catch container-specific problems.

## Option 1: Local Setup with `uv`

### 1. Install `uv`

On Windows, run the following in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Close and reopen your terminal afterward so the new `PATH` entry takes effect.

### 2. Sync the project

From the repository root, run:

```bash
uv sync
```

`uv` reads the project's `.python-version`, `pyproject.toml`, and `uv.lock`. It can download Python 3.12 if needed, create `.venv`, and install the project dependencies.

Run `uv sync` again after pulling changes that update the dependency files.

### 3. Start the app

Start the FastAPI backend:

```bash
uv run uvicorn hackathon.api.main:app --reload --port 8000
```

Confirm that the interactive docs load at <http://localhost:8000/docs>.

Optionally, start the Streamlit interface in a second terminal:

```bash
uv run streamlit run app.py
```

Streamlit serves at <http://localhost:8501>.

### Using `uv` during development

Run project commands with `uv run` so they use the project's environment without needing to activate `.venv` manually. For example:

```bash
uv run python --version
```

To add a library to the project:

```bash
uv add library-name
```

To add a development-only library:

```bash
uv add --dev library-name
```

To remove a library:

```bash
uv remove library-name
```

These commands update the project dependency configuration and lockfile. Commit changes to both `pyproject.toml` and `uv.lock` so other developers and the Docker build can use the updated dependencies.

You can also activate `.venv` manually if you prefer, but activation is not necessary when using `uv run`.

## Option 2: Run via Docker

With Docker installed, build and start the app from the repository root:

```bash
docker compose up --build
```

The container runs the API in an isolated Linux environment and exposes it at <http://localhost:8000>. SQLite data is kept in the `app_data` Docker volume, and the interactive docs are available at <http://localhost:8000/docs>.

After changing code or dependencies, rebuild and test the container when appropriate:

```bash
docker compose up --build
```
