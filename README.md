# Running and Developing the Application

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

```bash
uv run streamlit run app.py
```

Confirm that the terminal prints:

```text
Local URL: http://localhost:8501
```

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

The container runs the app in an isolated Linux environment and exposes Streamlit at <http://localhost:8501>.

After changing code or dependencies, rebuild and test the container when appropriate:

```bash
docker compose up --build
```
