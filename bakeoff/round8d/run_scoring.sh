#!/bin/zsh
# Round 8d scoring driver: read then judge each WOS arm (resumable; full_eval skips done rows).
set -e
cd "$R8D"
unset HERMES_HOME
PY=venv/bin/python
for arm in search_default search_verify3 recall_default; do
  echo "$(date) read $arm"
  $PY -I src/full_eval.py read $arm 6
  echo "$(date) judge $arm"
  $PY -I src/full_eval.py judge $arm 6
done
echo "$(date) score"
$PY -I src/full_score.py > results/full/score_stdout.json
echo "$(date) DONE"
