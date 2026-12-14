"""Start karmaAutoDesk with one command:  python run.py

One Python process: web app + API + task workers. No Docker, Redis or Postgres.
Data is kept in task_desk.db next to this file. Settings come from .env.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(ROOT / 'task_desk.db').as_posix()}")
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

if not (ROOT / ".env").exists():
    import secrets
    (ROOT / ".env").write_text(
        (ROOT / ".env.example").read_text(encoding="utf-8")
        .replace("CHANGE-to-a-long-random-string", secrets.token_hex(32))
        .replace("CHANGE-me-now", "Admin-" + secrets.token_hex(6)),
        encoding="utf-8",
    )
    print("Created .env with a random admin password. Open it to see ADMIN_EMAIL / ADMIN_PASSWORD.")

# Build the web app once, if Node is installed and it hasn't been built yet.
dist = ROOT / "frontend" / "dist" / "index.html"
if not dist.exists():
    npm = "npm.cmd" if os.name == "nt" else "npm"
    try:
        print("Building the web app (first run only)...")
        subprocess.run([npm, "install"], cwd=ROOT / "frontend", check=True)
        subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True)
    except (OSError, subprocess.CalledProcessError):
        print("Could not build the web app. Install Node.js, or copy a prebuilt frontend/dist folder.")

import uvicorn  # noqa: E402

port = int(os.environ.get("PORT") or os.environ.get("WEB_PORT") or 8080)
print(f"karmaAutoDesk: http://localhost:{port}")
uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="info")
