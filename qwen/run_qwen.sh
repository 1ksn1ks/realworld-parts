#!/usr/bin/env bash
# Usage: ./run_qwen.sh setup            (maintainer only, once)
#        ./run_qwen.sh <project_dir>    (set and forget)
# Relaunches Qwen Code in fresh sessions until the done flag exists. Logs in <dir>/qwen_runs.log
set -u
RULES=~/realworld-parts/qwen
if [ "$1" = "setup" ]; then
  DIR=~/realworld-parts; TASK="$RULES/QWEN_SETUP.md"; FLAG="$DIR/SETUP_DONE.txt"
else
  DIR="$(realpath "$1")"; TASK="$RULES/QWEN_RUN.md"; FLAG="$DIR/work/ALL_DONE.flag"
  mkdir -p "$DIR/work"
  chmod -R a-w ~/realworld-parts   # Qwen may read but never edit rules, palette or judge
fi
cd "$DIR"
n=0
while [ ! -f "$FLAG" ] && [ $n -lt 200 ]; do
  n=$((n+1)); echo "=== session $n $(date) ===" | tee -a "$DIR/qwen_runs.log"
  qwen --yolo -p "Read $TASK and follow it exactly. Project dir: $DIR. Continue from HANDOFF.md if present. End the session after a major step or when a fresh session is required." >> "$DIR/qwen_runs.log" 2>&1
  sleep 5
done
[ "$1" != "setup" ] && chmod -R u+w ~/realworld-parts
echo "finished after $n sessions" | tee -a "$DIR/qwen_runs.log"
