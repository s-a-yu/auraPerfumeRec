#!/bin/bash
# Start Aura locally: FastAPI (8000), Deep Research (5001, optional), React (3000).

GREEN='\033[0;32m'; BLUE='\033[0;34m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'

PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"
LOGS="$PROJECT_ROOT/logs"
mkdir -p "$LOGS"
PIDS=()

echo -e "${BLUE}Starting Aura${NC}\n"

# --- API (FastAPI) -----------------------------------------------------------
echo -e "${YELLOW}[1/3] API (FastAPI)${NC}"
cd "$PROJECT_ROOT/api"
if [ ! -d .venv ]; then
    echo "    creating api/.venv and installing requirements..."
    python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
fi
if [ ! -f .env ]; then
    echo -e "${RED}    api/.env is missing. Copy api/.env.example and fill in DATABASE_URL and SUPABASE_URL.${NC}"
    exit 1
fi
.venv/bin/uvicorn app.main:app --port 8000 > "$LOGS/api.log" 2>&1 &
PIDS+=($!); echo $! > "$LOGS/api.pid"
echo -e "${GREEN}    ✓ http://localhost:8000 (PID $!)${NC}\n"

# --- Deep Research (Flask, replaced by the agent in Phase 2) -----------------
echo -e "${YELLOW}[2/3] Deep Research (optional)${NC}"
cd "$PROJECT_ROOT/deepResearch"
if [ -f .env ]; then
    if [ ! -d venv ]; then
        echo "    creating deepResearch/venv and installing requirements..."
        python3 -m venv venv && ./venv/bin/pip install -q -r requirements.txt
    fi
    ./venv/bin/python server.py > "$LOGS/deepresearch.log" 2>&1 &
    PIDS+=($!); echo $! > "$LOGS/deepresearch.pid"
    echo -e "${GREEN}    ✓ http://localhost:5001 (PID $!)${NC}\n"
else
    echo -e "    skipped: deepResearch/.env not found (needs a Groq or Gemini key)\n"
fi

# --- Frontend (React) --------------------------------------------------------
echo -e "${YELLOW}[3/3] Frontend (React)${NC}"
cd "$PROJECT_ROOT/my-app"
if [ ! -f .env.local ]; then
    echo -e "${RED}    my-app/.env.local is missing. Copy my-app/.env.example and add your Supabase URL and publishable key.${NC}"
fi
[ -d node_modules ] || npm install
BROWSER=none npm start > "$LOGS/frontend.log" 2>&1 &
PIDS+=($!); echo $! > "$LOGS/frontend.pid"
echo -e "${GREEN}    ✓ http://localhost:3000 (PID $!)${NC}\n"

echo -e "Logs: tail -f logs/*.log    Stop: ./stop_all.sh or Ctrl+C\n"
trap "echo -e '\n${RED}Stopping...${NC}'; kill ${PIDS[*]} 2>/dev/null; exit" INT TERM
wait
