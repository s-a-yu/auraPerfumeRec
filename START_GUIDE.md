# Aura - Setup Guide

local development setup. to deploy, see [DEPLOY.md](DEPLOY.md).

first-time setup takes about 15 minutes, plus the catalog load (time depends on your upload speed).

## 1. supabase

1. create a free project at https://supabase.com and enable the `vector` extension (Database → Extensions).
2. **Connect → Session pooler**: copy the connection string and fill in your database password.
   use the session pooler, not the direct connection: the direct one needs IPv6, which Render's free tier doesn't have.
3. **Project Settings → API Keys**: note the project URL and the **publishable** key (`sb_publishable_...`).
   you don't need the secret key.
4. **Authentication**:
   - for local testing, turn off **Confirm email** (Sign In / Providers → Email). the built-in email service only sends 2 emails per hour and only to your team.
   - set **Site URL** to `http://localhost:3000` (URL Configuration).

## 2. api

```bash
cd api
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # runtime + test dependencies
cp .env.example .env          # then fill in DATABASE_URL and SUPABASE_URL
```

`api/.env`:

```bash
DATABASE_URL=postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
SUPABASE_URL=https://<ref>.supabase.co
CORS_ORIGINS=http://localhost:3000
GROQ_API_KEY=gsk_...                 # free at https://console.groq.com/keys
LLM_MODEL=groq:openai/gpt-oss-120b,groq:openai/gpt-oss-20b,groq:qwen/qwen3.8-27b
```

to try the agent without groq, install [ollama](https://ollama.com), run `ollama pull llama3.1:8b` and set `LLM_MODEL=ollama:llama3.1:8b`.
groq retires models over time; if `/chat` returns 502, check which models your key can use at https://console.groq.com/docs/models.

## 3. database schema

run `api/db/schema.sql` once, either in the Supabase SQL editor or with:

```bash
cd api && .venv/bin/python -c "import os,psycopg;from dotenv import load_dotenv;load_dotenv('.env');c=psycopg.connect(os.environ['DATABASE_URL']);c.execute(open('db/schema.sql').read());c.commit()"
```

it's safe to re-run: every statement is `if not exists` / `create or replace`.

## 4. load the catalog

1. download `fra_cleaned.csv` and `fra_perfumes.csv` from the [Fragrantica dataset on Kaggle](https://www.kaggle.com/datasets/olgagmiufana1/fragrantica-com-fragrance-dataset) into `api/data/` (gitignored).
2. try a dry run, then load:

```bash
cd api
.venv/bin/python -m scripts.load_fragrantica --dry-run --limit 200   # parse + embed only
.venv/bin/python -m scripts.load_fragrantica                         # ~23,900 perfumes
```

the loader is resumable: if the connection drops it reconnects, and re-running it skips perfumes that are already loaded. use `--reload-all` to re-embed everything (e.g. after changing the embedding text).

## 5. frontend

```bash
cd my-app
npm install
cp .env.example .env.local    # then fill in the values
```

`my-app/.env.local` (this is Create React App, so variables must start with `REACT_APP_`, not `VITE_`):

```bash
REACT_APP_SUPABASE_URL=https://<ref>.supabase.co
REACT_APP_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
REACT_APP_API_URL=http://localhost:8000
```

## 6. run

```bash
./start_all.sh     # api :8000, frontend :3000
./stop_all.sh
```

or run pieces individually:

```bash
npm run api        # fastapi with auto-reload
npm run frontend
npm test           # api unit tests
```

## troubleshooting

| symptom | fix |
|---------|-----|
| `email rate limit exceeded` on sign-up | turn off Confirm email for local testing, or set up custom SMTP (e.g. Resend) |
| `database "postgres..." does not exist` | two lines in `api/.env` got joined; each variable needs its own line |
| sign-up says the user already exists | delete the unconfirmed user under Authentication → Users |
| login does nothing / `Missing REACT_APP_SUPABASE_URL` in the console | check `my-app/.env.local` uses `REACT_APP_` names, then restart `npm start` |
| `/favorites` returns 401 | log in again; tokens expire after an hour and refresh automatically while the app is open |
| CORS error in the browser | add your frontend's URL to `CORS_ORIGINS` in `api/.env` |
| Ask Aura says "a lot of requests right now" | every model in the groq fallback chain hit its per-minute limit; wait a minute |
