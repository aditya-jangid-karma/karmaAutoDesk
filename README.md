# karmaAutoDesk

A dashboard that runs AI tasks and automations for your team. Write a task in plain English, run it now or on a schedule, and watch the answer arrive live. It can also sign in to saved portals and download bills.

Everything runs as one Python program with a SQLite file. No Docker, Redis or Postgres.

## Start it

You need Python 3.12 or newer, Node.js (to build the web page once) and, for portal tasks, Microsoft Edge.

1. `pip install -r backend/requirements.txt`
2. `python run.py` (on Windows you can double-click `start.bat`)
3. Open http://localhost:8080

The first start creates `.env` with a random admin password. Open `.env` to see `ADMIN_EMAIL` and `ADMIN_PASSWORD`. Restart the app after you change `.env`.

## Connect the models

| Model | What to set in `.env` |
|---|---|
| Local (Ollama) | `LOCAL_MODEL=ollama/<model>` and `LOCAL_API_BASE=http://<host>:11434` |
| Local (vLLM, LM Studio, llama.cpp) | `LOCAL_MODEL=hosted_vllm/<model>` and `LOCAL_API_BASE=http://<host>:8000/v1` |
| Claude | `ANTHROPIC_API_KEY` |
| Grok | `XAI_API_KEY` |
| Claude or Qwen through a `claude-setup` service on your network | `SETUP_URL` and `SETUP_KEY` |

If the `claude-setup` service does not answer, the task uses the local model instead. The Demo model needs no setup.

## The pages

| Page | What it is for |
|---|---|
| Automations | Tasks that run on a schedule or with Run now |
| New task | One task, or up to 1,000 at once |
| Skills | Instructions you can reuse |
| Connectors | Credentials for other apps |
| Portals | Website logins, stored encrypted |
| Run history | Every run, with CSV export |
| Users | Accounts and daily limits (admins only) |

## Portals and bills

1. Save the website, user name and password on the Portals page.
2. Choose that portal in an automation or task, and ask for the bills, statements or invoices.

The app signs in with Edge and saves PDFs in `downloads/<portal name>/`. It skips files that are already there. The password is typed only into the website and is never sent to an AI model.

For other website tasks, tick **Run in browser**. The AI then works through the site step by step.

## Where things are

| Path | What it does |
|---|---|
| `run.py` | Starts everything |
| `backend/app/llm_router.py` | The model list, and the function that calls any model |
| `backend/app/worker.py` | What happens for each task |
| `backend/app/web_tools.py` | Weather, links, search, portal sign-in and bill downloads |
| `backend/app/browser_agent.py` | Step-by-step browser tasks |
| `backend/app/scheduler.py` | Starts automations when they are due |
| `backend/app/routes/` | The API |
| `frontend/src/pages/` | The pages |
| `scripts/smoke_test.py` | Checks a running app: `python scripts/smoke_test.py http://localhost:8080 <email> <password> 100` |

## Good to know

- `.env`, `task_desk.db` and `downloads/` hold private data. Git ignores them. Back them up yourself.
- Keep `SECRET_KEY` the same. If it changes, saved portal passwords can't be read and must be entered again.
- If the app was off when an automation was due, it runs once at the next start.
- The app opens only on this computer (127.0.0.1). Put HTTPS in front of it before sharing it on a network.
- There is no limit on failed sign-in attempts yet.
