#!/bin/zsh
# Round 8e scoring driver: wait for retrieval, then read + judge each arm with round 8d's reader/judge (resumable).
set -e
cd "$R8D"
unset HERMES_HOME
PY=venv/bin/python
until grep -q "RETRIEVE DONE" logs/r8e_retrieve.log; do
  if [[ -e results/r8e/STOP ]]; then echo "STOP present"; exit 1; fi
  sleep 30
done
for arm in search_verify3_expand search_scroll2 recall_scroll2; do
  echo "$(date) read $arm"
  $PY -I "$(dirname $0)"/r8e_eval.py read $arm 8
  echo "$(date) judge $arm"
  $PY -I "$(dirname $0)"/r8e_eval.py judge $arm 6
done
echo "$(date) SCORING DONE"
