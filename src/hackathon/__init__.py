"""Single-command local launcher for ROSPIN Platform – Module 1."""

from __future__ import annotations

import os
import subprocess
import sys
import time


def main() -> None:
    """Initialize SQLite, seed demo data, and launch FastAPI + Streamlit together."""
    from hackathon.api.core.database import connect, init_db
    from hackathon.api.services.pdf_templates import backfill_search_index, ensure_default_templates
    from hackathon.api.services.seed import seed_demo_data

    init_db()
    db = connect()
    try:
        ensure_default_templates(db, seed_missing=False)
        seed_demo_data(db)
        backfill_search_index(db)
    finally:
        db.close()

    api_port = os.getenv("API_PORT", "8000")
    ui_port = os.getenv("UI_PORT", "8501")

    api_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "hackathon.api.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            api_port,
        ]
    )
    ui_env = os.environ.copy()
    ui_env.setdefault("API_URL", f"http://localhost:{api_port}")
    ui_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "app.py",
            "--server.port",
            ui_port,
        ],
        env=ui_env,
    )

    print(f"ROSPIN Platform started:\n  API: http://localhost:{api_port}/docs\n  UI:  http://localhost:{ui_port}")
    try:
        while api_proc.poll() is None and ui_proc.poll() is None:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for proc in (ui_proc, api_proc):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
