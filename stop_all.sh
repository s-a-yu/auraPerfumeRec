#!/bin/bash
# Stop the services started by start_all.sh.

PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"
LOGS="$PROJECT_ROOT/logs"

for name in api deepresearch frontend; do
    pid_file="$LOGS/$name.pid"
    [ -f "$pid_file" ] || continue
    pid=$(cat "$pid_file")
    if kill "$pid" 2>/dev/null; then
        echo "stopped $name (PID $pid)"
    fi
    rm -f "$pid_file"
done

# Anything still holding the ports (e.g. started by hand)
for port in 8000 5001 3000; do
    pids=$(lsof -ti tcp:$port 2>/dev/null)
    [ -n "$pids" ] && kill $pids 2>/dev/null && echo "freed port $port"
done
echo "done"
